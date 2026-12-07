import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionFactory
from app.models.automation import AutomationOutbox
from app.services.automation.service import AutomationService, dispatch_pending_outbox
from app.services.publishing.service import PublishingService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.automation.dispatch_outbox")
def dispatch_automation_outbox() -> dict[str, int]:
    async def run() -> list[tuple[UUID, int, str]]:
        async with SessionFactory() as session:
            return await dispatch_pending_outbox(session)

    events = asyncio.run(run())
    dispatched = 0
    dispatch_failures: list[tuple[UUID, int, Exception]] = []
    for event_id, attempt, event_type in events:
        try:
            if event_type == "TELEGRAM_POST_READY":
                process_automation_outbox.apply_async(
                    args=[str(event_id)],
                    task_id=f"automation-outbox-{event_id}-{attempt}",
                )
            elif event_type in {"PUBLISHING_JOB_READY", "PUBLISHING_JOB_POLL"}:
                process_publishing_job_event.apply_async(
                    args=[str(event_id)],
                    task_id=f"publishing-job-outbox-{event_id}-{attempt}",
                )
            else:
                raise ValueError(f"Unknown automation outbox event type: {event_type}")
            dispatched += 1
        except Exception as exc:
            dispatch_failures.append((event_id, attempt, exc))
            logger.exception(
                "Failed to enqueue automation outbox event",
                extra={"automation_outbox_id": str(event_id), "attempt": attempt},
            )

    if dispatch_failures:
        async def record_failures() -> None:
            async with SessionFactory() as session:
                for event_id, attempt, exc in dispatch_failures:
                    event = await session.scalar(
                        select(AutomationOutbox).where(AutomationOutbox.id == event_id)
                    )
                    if event is None or event.processed_at:
                        continue
                    event.last_enqueued_at = None
                    event.available_at = datetime.now(timezone.utc) + timedelta(
                        seconds=min(2 ** min(attempt, 8), 300)
                    )
                    event.last_error = f"Celery dispatch failed: {type(exc).__name__}"
                await session.commit()

        asyncio.run(record_failures())

    return {"dispatched": dispatched, "failed": len(dispatch_failures)}


@celery_app.task(name="app.automation.process_outbox")
def process_automation_outbox(outbox_id: str) -> dict[str, object]:
    async def run() -> dict[str, object]:
        async with SessionFactory() as session:
            return await AutomationService(session).process_outbox(UUID(outbox_id))

    try:
        return asyncio.run(run())
    except Exception as exc:
        logger.exception(
            "Automation outbox processing failed",
            extra={"automation_outbox_id": outbox_id},
        )

        async def record_failure() -> None:
            async with SessionFactory() as session:
                event = await session.scalar(
                    select(AutomationOutbox).where(
                        AutomationOutbox.id == UUID(outbox_id)
                    )
                )
                if event is None or event.processed_at:
                    return
                event.last_enqueued_at = None
                event.available_at = datetime.now(timezone.utc) + timedelta(
                    seconds=min(2 ** min(event.attempt_count, 8), 300)
                )
                event.last_error = f"{type(exc).__name__}: {str(exc)[:500]}"
                await session.commit()

        asyncio.run(record_failure())
        raise


@celery_app.task(
    name="app.publishing.job_ready",
    soft_time_limit=3540,
    time_limit=3600,
)
def process_publishing_job_event(outbox_id: str) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            result = await PublishingService(session).process_outbox_event(UUID(outbox_id))
            logger.info(
                "Publishing outbox event processed",
                extra={"automation_outbox_id": outbox_id, "status": result["status"]},
            )
            return result

    return asyncio.run(run())


@celery_app.task(name="app.publishing.recover_expired_claims")
def recover_expired_publishing_claims() -> dict[str, int]:
    async def run() -> dict[str, int]:
        async with SessionFactory() as session:
            return await PublishingService(session).recover_expired_claims()

    return asyncio.run(run())
