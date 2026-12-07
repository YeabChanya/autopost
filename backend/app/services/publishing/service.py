import logging
import math
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import decrypt_social_secret
from app.models.automation import AutomationOutbox, PublishingJob, PublishingLog
from app.models.social import SocialAccount, SocialPlatformName
from app.schemas.publishing import TikTokApprovalRequest
from app.services.automation.service import add_publishing_job_event
from app.services.publishing.base import BaseSocialPublisher
from app.services.publishing.factory import publisher_for
from app.services.publishing.media import load_job_media
from app.services.publishing.types import (
    MediaAsset,
    PublisherContext,
    PublishingError,
    PublishingOutcome,
)
from app.services.social.service import SocialAccountService, SocialOAuthError

logger = logging.getLogger(__name__)
MAX_PUBLISH_RETRIES = 3
MAX_STATUS_POLLS = 30
CLAIM_SECONDS = 3700


class PublishingServiceError(Exception):
    def __init__(self, category: str, *, status_code: int = 400) -> None:
        self.category = category
        self.status_code = status_code
        super().__init__(category)


class PublishingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = get_settings()

    async def list_jobs(
        self,
        user_id: UUID,
        *,
        status_filter: str | None,
        platform: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[tuple[PublishingJob, str]], int]:
        filters = [PublishingJob.user_id == user_id]
        if status_filter:
            filters.append(PublishingJob.status == status_filter)
        if platform:
            filters.append(PublishingJob.platform == platform)
        total = await self.session.scalar(
            select(func.count()).select_from(PublishingJob).where(*filters)
        )
        result = await self.session.execute(
            select(PublishingJob, SocialAccount.account_name)
            .join(SocialAccount, SocialAccount.id == PublishingJob.social_account_id)
            .where(*filters)
            .order_by(PublishingJob.created_at.desc(), PublishingJob.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.all()), int(total or 0)

    async def get_job(
        self,
        user_id: UUID,
        job_id: UUID,
    ) -> tuple[PublishingJob, str] | None:
        result = await self.session.execute(
            select(PublishingJob, SocialAccount.account_name)
            .join(SocialAccount, SocialAccount.id == PublishingJob.social_account_id)
            .options(selectinload(PublishingJob.logs))
            .where(PublishingJob.user_id == user_id, PublishingJob.id == job_id)
        )
        return result.one_or_none()

    async def account_name_for_job(self, job: PublishingJob) -> str:
        account = await self._account_for_job(job)
        return account.account_name

    async def cancel_job(self, user_id: UUID, job_id: UUID) -> PublishingJob:
        job = await self._owned_job(user_id, job_id, lock=True)
        if job.status not in {"PENDING", "SCHEDULED", "AWAITING_APPROVAL", "RETRYING"}:
            raise PublishingServiceError("job_cannot_be_cancelled")
        job.status = "CANCELLED"
        job.error_code = None
        job.error_message = None
        job.claim_expires_at = None
        self._log(job, "CANCELLED", "Publishing was cancelled by the user")
        await self.session.commit()
        return job

    async def retry_job(self, user_id: UUID, job_id: UUID) -> PublishingJob:
        job = await self._owned_job(user_id, job_id, lock=True)
        if job.status != "FAILED":
            raise PublishingServiceError("only_failed_jobs_can_be_retried")
        job.status = "RETRYING"
        job.error_code = None
        job.error_message = None
        job.scheduled_at = datetime.now(timezone.utc)
        job.retry_count += 1
        job.claim_expires_at = None
        await add_publishing_job_event(
            self.session,
            job,
            delivery_key=f"manual-retry:{job.retry_count}:{uuid4()}",
        )
        self._log(job, "RETRYING", "Publishing retry was requested")
        await self.session.commit()
        return job

    async def tiktok_options(self, user_id: UUID, job_id: UUID) -> dict[str, Any]:
        job = await self._owned_job(user_id, job_id)
        if job.platform != SocialPlatformName.TIKTOK.value:
            raise PublishingServiceError("tiktok_approval_not_applicable")
        if job.status != "AWAITING_APPROVAL":
            raise PublishingServiceError("job_not_awaiting_approval")
        account = await self._account_for_job(job)
        try:
            publisher, _ = await self._publisher_context(job, account, [])
            publisher.validate_account()
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                creator = await publisher.get_creator_info(client)
        except PublishingError as exc:
            raise PublishingServiceError(exc.code, status_code=502) from exc
        except SocialOAuthError as exc:
            raise PublishingServiceError(exc.category, status_code=502) from exc
        return creator

    async def approve_tiktok(
        self,
        user_id: UUID,
        job_id: UUID,
        approval: TikTokApprovalRequest,
    ) -> PublishingJob:
        if not approval.user_consented:
            raise PublishingServiceError("tiktok_explicit_consent_required")
        job = await self._owned_job(user_id, job_id, lock=True)
        if job.platform != SocialPlatformName.TIKTOK.value:
            raise PublishingServiceError("tiktok_approval_not_applicable")
        if job.status != "AWAITING_APPROVAL":
            raise PublishingServiceError("job_not_awaiting_approval")
        account = await self._account_for_job(job)
        try:
            publisher, _ = await self._publisher_context(job, account, [])
            publisher.validate_account()
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                creator = await publisher.get_creator_info(client)
        except PublishingError as exc:
            raise PublishingServiceError(exc.code, status_code=502) from exc
        except SocialOAuthError as exc:
            raise PublishingServiceError(exc.category, status_code=502) from exc
        privacy_levels = creator.get("privacy_level_options")
        if not isinstance(privacy_levels, list) or approval.privacy_level not in privacy_levels:
            raise PublishingServiceError("tiktok_privacy_level_unavailable")
        options = approval.model_dump()
        for request_key, creator_key in (
            ("disable_comment", "comment_disabled"),
            ("disable_duet", "duet_disabled"),
            ("disable_stitch", "stitch_disabled"),
        ):
            if creator.get(creator_key) is True:
                options[request_key] = True
        content_payload = dict(job.content_payload)
        content_payload["tiktok_options"] = options
        job.content_payload = content_payload
        now = datetime.now(timezone.utc)
        delay_seconds = max(0, math.ceil((job.scheduled_at - now).total_seconds()))
        job.status = "SCHEDULED" if delay_seconds else "PENDING"
        await add_publishing_job_event(
            self.session,
            job,
            delivery_key="tiktok-approved",
            delay_seconds=delay_seconds,
        )
        self._log(job, "APPROVED", "TikTok publishing was explicitly approved")
        await self.session.commit()
        return job

    async def process_outbox_event(self, outbox_id: UUID) -> dict[str, str]:
        event = await self.session.scalar(
            select(AutomationOutbox)
            .where(AutomationOutbox.id == outbox_id)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return {"status": "locked_or_missing"}
        if event.processed_at:
            return {"status": "duplicate"}
        job = await self.session.scalar(
            select(PublishingJob)
            .where(PublishingJob.id == event.publishing_job_id)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            event.processed_at = datetime.now(timezone.utc)
            event.last_error = "publishing_job_not_found"
            await self.session.commit()
            return {"status": "job_missing"}

        now = datetime.now(timezone.utc)
        is_poll = event.event_type == "PUBLISHING_JOB_POLL"
        allowed_statuses = {"PROCESSING"} if is_poll else {"PENDING", "SCHEDULED", "RETRYING"}
        if job.status not in allowed_statuses:
            event.processed_at = now
            await self.session.commit()
            return {"status": "job_not_ready"}
        if job.scheduled_at > now:
            event.processed_at = now
            await self.session.commit()
            return {"status": "not_due"}
        if job.claim_expires_at and job.claim_expires_at > now:
            event.processed_at = now
            await self.session.commit()
            return {"status": "already_claimed"}

        event.processed_at = now
        event.last_error = None
        job.status = "PROCESSING" if is_poll else "UPLOADING"
        job.attempt_count += 0 if is_poll else 1
        job.started_at = job.started_at or now
        job.claim_expires_at = now + timedelta(seconds=CLAIM_SECONDS)
        self._log(
            job,
            "STATUS_CHECKING" if is_poll else "PUBLISHING",
            "Checking provider status" if is_poll else "Publishing attempt started",
        )
        await self.session.commit()
        await self._run_claimed_job(job.id, is_poll=is_poll)
        return {"status": "processed"}

    async def recover_expired_claims(self) -> dict[str, int]:
        now = datetime.now(timezone.utc)
        result = await self.session.execute(
            select(PublishingJob)
            .where(
                PublishingJob.claim_expires_at <= now,
                PublishingJob.status.in_(("UPLOADING", "PROCESSING")),
            )
            .order_by(PublishingJob.claim_expires_at.asc())
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        jobs = list(result.scalars().all())
        recovered = 0
        unknown = 0
        for job in jobs:
            expired_at = job.claim_expires_at
            job.claim_expires_at = None
            if job.status == "UPLOADING":
                job.status = "UNKNOWN"
                job.error_code = "publishing_attempt_interrupted"
                job.error_message = (
                    "The worker stopped during publishing; provider status could not be confirmed"
                )
                self._log(
                    job,
                    "UNKNOWN",
                    "Worker stopped during an external publishing attempt; automatic retry was withheld",
                )
                unknown += 1
                continue
            delivery = f"recovered-poll:{expired_at.isoformat() if expired_at else 'unknown'}"
            await add_publishing_job_event(
                self.session,
                job,
                delivery_key=delivery,
                event_type="PUBLISHING_JOB_POLL",
            )
            recovered += 1
        await self.session.commit()
        return {"recovered": recovered, "unknown": unknown}

    async def _run_claimed_job(self, job_id: UUID, *, is_poll: bool) -> None:
        job = await self.session.get(PublishingJob, job_id)
        if job is None:
            return
        try:
            account = await self._account_for_job(job)
            async with tempfile.TemporaryDirectory(prefix="autopost-publish-") as workdir:
                media = await load_job_media(self.session, job, self.settings, workdir)
                publisher, _ = await self._publisher_context(job, account, media)
                publisher.validate_account()
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(180.0, connect=15.0),
                    follow_redirects=False,
                ) as client:
                    if is_poll:
                        outcome = await publisher.get_publish_status(
                            client,
                            job.provider_processing_id or "",
                            job.provider_processing_data or {},
                        )
                    else:
                        outcome = await publisher.publish_post(client)
            await self._apply_outcome(job, outcome, is_poll=is_poll)
        except PublishingError as exc:
            await self._apply_error(job, exc, is_poll=is_poll)
        except SocialOAuthError as exc:
            await self._apply_error(
                job,
                PublishingError(f"social_account_{exc.category}"),
                is_poll=is_poll,
            )
        except Exception as exc:
            logger.error(
                "Unexpected publishing execution error",
                extra={
                    "publishing_job_id": str(job.id),
                    "platform": job.platform,
                    "error_type": type(exc).__name__,
                },
            )
            await self._apply_error(
                job,
                PublishingError("internal_publishing_error", ambiguous=True),
                is_poll=is_poll,
            )

    async def _apply_outcome(
        self,
        job: PublishingJob,
        outcome: PublishingOutcome,
        *,
        is_poll: bool,
    ) -> None:
        now = datetime.now(timezone.utc)
        previous_poll_count = int((job.provider_processing_data or {}).get("_poll_attempts", 0))
        job.error_code = None
        job.error_message = None
        job.external_post_id = outcome.external_post_id or job.external_post_id
        job.external_post_url = outcome.external_post_url or job.external_post_url
        job.provider_processing_id = (
            outcome.provider_processing_id or job.provider_processing_id
        )
        job.provider_processing_data = outcome.provider_processing_data or {}
        job.claim_expires_at = None
        if outcome.status == "PUBLISHED":
            job.status = "PUBLISHED"
            job.published_at = now
            self._log(job, "PUBLISHED", outcome.log_message)
        elif outcome.status == "PROCESSING":
            job.status = "PROCESSING"
            poll_count = previous_poll_count + (1 if is_poll else 0)
            job.provider_processing_data = {
                **(job.provider_processing_data or {}),
                "_poll_attempts": poll_count,
            }
            if poll_count >= MAX_STATUS_POLLS:
                job.status = "UNKNOWN"
                job.error_code = "provider_status_timeout"
                job.error_message = "The provider did not confirm the publishing outcome in time"
                self._log(job, "UNKNOWN", job.error_message)
            else:
                delay = min(15 * (2 ** min(poll_count, 4)), 300)
                await add_publishing_job_event(
                    self.session,
                    job,
                    delivery_key=f"poll:{poll_count}:{uuid4()}",
                    delay_seconds=delay,
                    event_type="PUBLISHING_JOB_POLL",
                )
                self._log(job, "PROCESSING", outcome.log_message)
        else:
            raise PublishingError("provider_outcome_invalid", ambiguous=True)
        await self.session.commit()

    async def _apply_error(
        self,
        job: PublishingJob,
        error: PublishingError,
        *,
        is_poll: bool,
    ) -> None:
        job.claim_expires_at = None
        job.error_code = error.code[:80]
        job.error_message = error.code.replace("_", " ")
        if error.ambiguous:
            job.status = "UNKNOWN"
            self._log(job, "UNKNOWN", "Provider outcome is ambiguous; automatic retry was withheld")
        elif error.unsupported:
            job.status = "UNSUPPORTED"
            self._log(job, "UNSUPPORTED", error.code.replace("_", " "))
        elif is_poll and error.retryable:
            poll_count = int((job.provider_processing_data or {}).get("_poll_attempts", 0)) + 1
            if poll_count >= MAX_STATUS_POLLS:
                job.status = "UNKNOWN"
                job.error_code = "provider_status_timeout"
                job.error_message = "The provider did not confirm the publishing outcome in time"
                self._log(job, "UNKNOWN", job.error_message)
            else:
                job.status = "PROCESSING"
                job.provider_processing_data = {
                    **(job.provider_processing_data or {}),
                    "_poll_attempts": poll_count,
                }
                await add_publishing_job_event(
                    self.session,
                    job,
                    delivery_key=f"poll-retry:{poll_count}:{uuid4()}",
                    delay_seconds=min(15 * (2 ** min(poll_count, 4)), 300),
                    event_type="PUBLISHING_JOB_POLL",
                )
                self._log(job, "PROCESSING", "Provider status check will be retried")
        elif error.retryable and job.retry_count < MAX_PUBLISH_RETRIES:
            job.retry_count += 1
            job.status = "RETRYING"
            delay = min(30 * (2 ** (job.retry_count - 1)), 300)
            await add_publishing_job_event(
                self.session,
                job,
                delivery_key=f"retry:{job.retry_count}:{uuid4()}",
                delay_seconds=delay,
            )
            self._log(job, "RETRYING", "A safe publishing retry was scheduled")
        else:
            job.status = "FAILED"
            self._log(job, "FAILED", error.code.replace("_", " "))
        await self.session.commit()

    async def _publisher_context(
        self,
        job: PublishingJob,
        account: SocialAccount,
        media: list[MediaAsset],
    ) -> tuple[BaseSocialPublisher, PublisherContext]:
        context = PublisherContext(
            job=job,
            account=account,
            access_token="",
            settings=self.settings,
            media=media,
            session=self.session,
        )
        publisher = publisher_for(context)
        publisher.validate_account()
        try:
            await SocialAccountService(self.session)._refresh_if_needed(account)
        except (httpx.TimeoutException, httpx.NetworkError):
            raise PublishingError("social_token_refresh_network_error", retryable=True) from None
        await self.session.commit()
        token_ciphertext = account.encrypted_access_token
        if not token_ciphertext:
            raise PublishingError("social_account_token_missing")
        try:
            token = decrypt_social_secret(token_ciphertext)
        except ValueError:
            raise PublishingError("social_account_token_unreadable") from None
        context.access_token = token
        return publisher, context

    async def _account_for_job(self, job: PublishingJob) -> SocialAccount:
        account = await self.session.scalar(
            select(SocialAccount).where(
                SocialAccount.id == job.social_account_id,
                SocialAccount.user_id == job.user_id,
            )
        )
        if account is None:
            raise PublishingError("social_account_not_found")
        return account

    async def _owned_job(
        self,
        user_id: UUID,
        job_id: UUID,
        *,
        lock: bool = False,
    ) -> PublishingJob:
        statement = select(PublishingJob).where(
            PublishingJob.id == job_id,
            PublishingJob.user_id == user_id,
        )
        if lock:
            statement = statement.with_for_update()
        job = await self.session.scalar(statement)
        if job is None:
            raise PublishingServiceError("publishing_job_not_found", status_code=404)
        return job

    def _log(self, job: PublishingJob, status: str, message: str) -> None:
        self.session.add(
            PublishingLog(
                publishing_job_id=job.id,
                user_id=job.user_id,
                event_type=status,
                status=status,
                message=message[:1000],
                details={"platform": job.platform},
            )
        )
