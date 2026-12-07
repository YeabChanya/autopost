import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.automation import (
    AutomationDestination,
    AutomationExecution,
    AutomationOutbox,
    AutomationRule,
    PublishingJob,
)
from app.models.social import SocialAccount
from app.models.telegram import TelegramMessage, TelegramSource
from app.schemas.automation import (
    AutomationConditions,
    AutomationDestinationInput,
    AutomationRuleCreate,
    AutomationRuleUpdate,
)

PLATFORM_CONTENT_TYPES: dict[str, set[str]] = {
    "FACEBOOK": {"TEXT", "PHOTO", "ALBUM", "VIDEO"},
    "INSTAGRAM": {"PHOTO", "ALBUM", "VIDEO"},
    "TIKTOK": {"PHOTO", "ALBUM", "VIDEO"},
    "YOUTUBE": {"VIDEO"},
}

REQUIRED_PUBLISH_PERMISSIONS: dict[str, dict[str, list[str]]] = {
    "FACEBOOK": {
        content_type: ["pages_manage_posts"]
        for content_type in ("TEXT", "PHOTO", "ALBUM", "VIDEO")
    },
    "INSTAGRAM": {
        content_type: ["instagram_content_publish"]
        for content_type in ("PHOTO", "ALBUM", "VIDEO")
    },
    "TIKTOK": {
        "PHOTO": ["video.publish"],
        "ALBUM": ["video.publish"],
        "VIDEO": ["video.publish"],
    },
    "YOUTUBE": {"VIDEO": ["https://www.googleapis.com/auth/youtube.upload"]},
}

class AutomationValidationError(Exception):
    def __init__(self, category: str, message: str | None = None) -> None:
        self.category = category
        super().__init__(message or category)


def normalize_hashtags(values: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        for token in re.split(r"[\s,]+", value.strip()):
            token = token.lstrip("#")
            token = re.sub(r"^[^\w]+|[^\w]+$", "", token, flags=re.UNICODE)
            if not token:
                continue
            hashtag = f"#{token}"
            key = hashtag.casefold()
            if key not in seen:
                normalized.append(hashtag)
                seen.add(key)
    return normalized


def extract_hashtags(text: str) -> list[str]:
    return normalize_hashtags(re.findall(r"(?<![\w/])#([\w]+)", text, flags=re.UNICODE))


def _without_hashtags(text: str) -> str:
    text = re.sub(r"(?<![\w/])#[\w]+", "", text, flags=re.UNICODE)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([,.;!?])", r"\1", text)
    return text.strip()


def caption_for_destination(
    destination: AutomationDestination,
    original_caption: str,
    channel_name: str,
    post_date: str,
    hashtags: list[str],
) -> str:
    if destination.caption_mode == "CUSTOM":
        return destination.caption_template or ""
    if destination.caption_mode == "PREFIX_SUFFIX":
        parts = [
            destination.caption_prefix or "",
            original_caption,
            destination.caption_suffix or "",
        ]
        return "\n".join(part for part in parts if part)
    if destination.caption_mode == "TEMPLATE":
        values = {
            "original_caption": _without_hashtags(original_caption),
            "channel_name": channel_name,
            "post_date": post_date,
            "hashtags": " ".join(hashtags),
        }
        template = destination.caption_template or ""
        return re.sub(
            r"\{([^{}]+)\}",
            lambda match: values.get(match.group(1), ""),
            template,
        )
    return original_caption


def hashtags_for_destination(destination: AutomationDestination, original_caption: str) -> list[str]:
    original = extract_hashtags(original_caption)
    configured = normalize_hashtags(destination.hashtags or [])
    if destination.hashtag_mode == "REPLACE":
        return configured
    if destination.hashtag_mode == "REMOVE":
        removed = {tag.casefold() for tag in configured}
        return [tag for tag in original if tag.casefold() not in removed]
    return normalize_hashtags(original + configured)


def render_destination_content(
    destination: AutomationDestination,
    original_caption: str,
    channel_name: str,
    post_date: str,
) -> tuple[str, list[str]]:
    hashtags = hashtags_for_destination(destination, original_caption)
    caption = caption_for_destination(
        destination,
        original_caption,
        channel_name,
        post_date,
        hashtags,
    )
    hashtags = normalize_hashtags(hashtags + extract_hashtags(caption))
    if (
        destination.caption_mode == "TEMPLATE"
        and "{hashtags}" in (destination.caption_template or "")
    ):
        return caption, hashtags
    body = _without_hashtags(caption)
    rendered = "\n".join(part for part in (body, " ".join(hashtags)) if part)
    return rendered, hashtags


def source_post_key(source_id: UUID, messages: list[TelegramMessage]) -> str:
    first = messages[0]
    if first.media_group_id:
        return f"{source_id}:album:{first.media_group_id}"
    return f"{source_id}:message:{first.id}"


def content_type_for(messages: list[TelegramMessage]) -> str:
    if messages[0].media_group_id:
        media_types = {
            item.media_type.upper()
            for message in messages
            for item in message.media
        }
        if not media_types or not media_types.issubset({"PHOTO", "VIDEO"}):
            return "UNSUPPORTED"
        return "ALBUM"
    message_type = messages[0].message_type.upper()
    return message_type if message_type in {"TEXT", "PHOTO", "VIDEO", "DOCUMENT"} else "UNSUPPORTED"


def condition_matches(
    conditions: dict[str, Any],
    content_type: str,
    source_id: UUID,
    content_text: str,
) -> tuple[bool, dict[str, Any]]:
    parsed = AutomationConditions.model_validate(conditions)
    checks = {
        "content_type": content_type in parsed.content_types,
        "source": not parsed.source_ids or source_id in parsed.source_ids,
        "text_contains": not parsed.text_contains
        or parsed.text_contains.casefold() in content_text.casefold(),
    }
    return all(checks.values()), checks


def required_permissions(platform: str, content_type: str) -> list[str]:
    return REQUIRED_PUBLISH_PERMISSIONS.get(platform, {}).get(content_type, [])


def destination_eligibility(
    account: SocialAccount,
    content_type: str,
) -> tuple[bool, list[str], str | None]:
    if content_type not in PLATFORM_CONTENT_TYPES.get(account.platform.value, set()):
        return False, [], "content_type_unsupported"
    if not account.is_active or account.connection_status != "CONNECTED":
        return False, [], "account_not_connected"
    required = required_permissions(account.platform.value, content_type)
    granted = {scope.casefold() for scope in (account.scopes or [])}
    missing = [scope for scope in required if scope.casefold() not in granted]
    if missing:
        return False, missing, "publish_permission_missing"
    return True, [], None


def outbox_event_key(source_id: UUID, message: TelegramMessage) -> str:
    if message.media_group_id:
        return f"telegram:{source_id}:album:{message.media_group_id}"
    return f"telegram:{source_id}:message:{message.id}"


async def add_post_ready_event(session: AsyncSession, message: TelegramMessage) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    delay = settings.telegram_album_aggregation_seconds if message.media_group_id else 0
    statement = (
        pg_insert(AutomationOutbox)
        .values(
            id=uuid4(),
            event_type="TELEGRAM_POST_READY",
            source_id=message.source_id,
            message_id=message.id,
            media_group_id=message.media_group_id,
            event_key=outbox_event_key(message.source_id, message),
            available_at=now + timedelta(seconds=delay),
        )
        .on_conflict_do_nothing(index_elements=["event_key"])
    )
    await session.execute(statement)


async def add_publishing_job_event(
    session: AsyncSession,
    job: PublishingJob,
    delivery_key: str = "initial",
    delay_seconds: int = 0,
    event_type: str = "PUBLISHING_JOB_READY",
) -> None:
    statement = (
        pg_insert(AutomationOutbox)
        .values(
            id=uuid4(),
            event_type=event_type,
            publishing_job_id=job.id,
            event_key=f"publishing-job:{job.idempotency_key}:{delivery_key}",
            available_at=datetime.now(timezone.utc) + timedelta(seconds=delay_seconds),
        )
        .on_conflict_do_nothing(index_elements=["event_key"])
    )
    await session.execute(statement)


class AutomationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _rule_query():
        return select(AutomationRule).options(
            selectinload(AutomationRule.destinations).selectinload(
                AutomationDestination.social_account
            )
        )

    async def get_rule(self, user_id: UUID, rule_id: UUID) -> AutomationRule:
        rule = await self.session.scalar(
            self._rule_query().where(
                AutomationRule.id == rule_id,
                AutomationRule.user_id == user_id,
                AutomationRule.deleted_at.is_(None),
            )
        )
        if rule is None:
            raise AutomationValidationError("rule_not_found")
        return rule

    async def list_rules(
        self,
        user_id: UUID,
        limit: int,
        offset: int,
        is_active: bool | None = None,
    ) -> tuple[list[AutomationRule], int, dict[UUID, AutomationExecution]]:
        filters = [
            AutomationRule.user_id == user_id,
            AutomationRule.deleted_at.is_(None),
        ]
        if is_active is not None:
            filters.append(AutomationRule.is_active.is_(is_active))
        total = await self.session.scalar(
            select(func.count()).select_from(AutomationRule).where(*filters)
        )
        result = await self.session.execute(
            self._rule_query()
            .where(*filters)
            .order_by(
                AutomationRule.priority.desc(),
                AutomationRule.created_at.asc(),
                AutomationRule.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        rules = list(result.scalars().all())
        executions_by_rule: dict[UUID, AutomationExecution] = {}
        if rules:
            latest = await self.session.execute(
                select(AutomationExecution)
                .where(
                    AutomationExecution.user_id == user_id,
                    AutomationExecution.automation_rule_id.in_([rule.id for rule in rules]),
                )
                .order_by(AutomationExecution.created_at.desc(), AutomationExecution.id.desc())
            )
            for execution in latest.scalars().all():
                executions_by_rule.setdefault(execution.automation_rule_id, execution)
        return rules, int(total or 0), executions_by_rule

    async def _validate_owned_accounts(
        self,
        user_id: UUID,
        destinations: list[AutomationDestinationInput],
    ) -> dict[UUID, SocialAccount]:
        account_ids = [destination.social_account_id for destination in destinations]
        result = await self.session.execute(
            select(SocialAccount).where(
                SocialAccount.user_id == user_id,
                SocialAccount.id.in_(account_ids),
            )
        )
        accounts = {account.id: account for account in result.scalars().all()}
        if len(accounts) != len(set(account_ids)):
            raise AutomationValidationError(
                "destination_account_not_found",
                "One or more destination accounts are unavailable to this user",
            )
        return accounts

    async def _validate_conditions(self, user_id: UUID, conditions: AutomationConditions) -> None:
        if not conditions.source_ids:
            return
        result = await self.session.execute(
            select(TelegramSource.id).where(
                TelegramSource.user_id == user_id,
                TelegramSource.id.in_(conditions.source_ids),
            )
        )
        if len(result.scalars().all()) != len(conditions.source_ids):
            raise AutomationValidationError(
                "telegram_source_not_found",
                "One or more Telegram sources are unavailable to this user",
            )

    async def create_rule(self, user_id: UUID, payload: AutomationRuleCreate) -> AutomationRule:
        await self._validate_conditions(user_id, payload.conditions)
        await self._validate_owned_accounts(user_id, payload.destinations)
        rule = AutomationRule(
            user_id=user_id,
            name=payload.name.strip(),
            description=payload.description,
            trigger_type=payload.trigger_type,
            conditions=payload.conditions.model_dump(mode="json"),
            priority=payload.priority,
            publishing_delay_seconds=payload.publishing_delay_seconds,
            automatic_publishing=payload.automatic_publishing,
            is_active=payload.is_active,
        )
        rule.destinations = [
            AutomationDestination(
                social_account_id=destination.social_account_id,
                is_enabled=destination.is_enabled,
                caption_mode=destination.caption_mode,
                caption_template=destination.caption_template,
                caption_prefix=destination.caption_prefix,
                caption_suffix=destination.caption_suffix,
                hashtags=normalize_hashtags(destination.hashtags),
                hashtag_mode=destination.hashtag_mode,
            )
            for destination in payload.destinations
        ]
        self.session.add(rule)
        await self.session.commit()
        return await self.get_rule(user_id, rule.id)

    async def update_rule(
        self,
        user_id: UUID,
        rule_id: UUID,
        payload: AutomationRuleUpdate,
    ) -> AutomationRule:
        rule = await self.get_rule(user_id, rule_id)
        changes = payload.model_dump(exclude_unset=True)
        destinations = changes.pop("destinations", None)
        conditions = changes.get("conditions")
        if conditions is not None:
            parsed_conditions = AutomationConditions.model_validate(conditions)
            await self._validate_conditions(user_id, parsed_conditions)
            changes["conditions"] = parsed_conditions.model_dump(mode="json")
        for field, value in changes.items():
            setattr(rule, field, value)
        if destinations is not None:
            await self._validate_owned_accounts(user_id, payload.destinations or [])
            requested = {
                item.social_account_id: item
                for item in payload.destinations or []
            }
            current_by_account = {
                item.social_account_id: item
                for item in rule.destinations
            }
            for account_id, current in current_by_account.items():
                destination = requested.pop(account_id, None)
                if destination is None:
                    rule.destinations.remove(current)
                    continue
                current.is_enabled = destination.is_enabled
                current.caption_mode = destination.caption_mode
                current.caption_template = destination.caption_template
                current.caption_prefix = destination.caption_prefix
                current.caption_suffix = destination.caption_suffix
                current.hashtags = normalize_hashtags(destination.hashtags)
                current.hashtag_mode = destination.hashtag_mode
            for destination in requested.values():
                rule.destinations.append(
                    AutomationDestination(
                        social_account_id=destination.social_account_id,
                        is_enabled=destination.is_enabled,
                        caption_mode=destination.caption_mode,
                        caption_template=destination.caption_template,
                        caption_prefix=destination.caption_prefix,
                        caption_suffix=destination.caption_suffix,
                        hashtags=normalize_hashtags(destination.hashtags),
                        hashtag_mode=destination.hashtag_mode,
                    )
                )
        await self.session.commit()
        return await self.get_rule(user_id, rule.id)

    async def set_active(self, user_id: UUID, rule_id: UUID, is_active: bool) -> AutomationRule:
        rule = await self.get_rule(user_id, rule_id)
        rule.is_active = is_active
        await self.session.commit()
        return await self.get_rule(user_id, rule.id)

    async def delete_rule(self, user_id: UUID, rule_id: UUID) -> None:
        rule = await self.get_rule(user_id, rule_id)
        rule.is_active = False
        rule.deleted_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def duplicate_rule(self, user_id: UUID, rule_id: UUID) -> AutomationRule:
        original = await self.get_rule(user_id, rule_id)
        payload = AutomationRuleCreate(
            name=f"{original.name} (copy)"[:200],
            description=original.description,
            trigger_type="NEW_TELEGRAM_POST",
            conditions=original.conditions,
            priority=original.priority,
            publishing_delay_seconds=original.publishing_delay_seconds,
            automatic_publishing=original.automatic_publishing,
            is_active=False,
            destinations=[
                AutomationDestinationInput(
                    social_account_id=destination.social_account_id,
                    is_enabled=destination.is_enabled,
                    caption_mode=destination.caption_mode,
                    caption_template=destination.caption_template,
                    caption_prefix=destination.caption_prefix,
                    caption_suffix=destination.caption_suffix,
                    hashtags=destination.hashtags,
                    hashtag_mode=destination.hashtag_mode,
                )
                for destination in original.destinations
            ],
        )
        return await self.create_rule(user_id, payload)

    async def _load_post(
        self,
        user_id: UUID,
        message_id: UUID,
    ) -> tuple[TelegramSource, list[TelegramMessage]]:
        message = await self.session.scalar(
            select(TelegramMessage)
            .join(TelegramSource)
            .options(
                selectinload(TelegramMessage.media),
                selectinload(TelegramMessage.source),
            )
            .where(
                TelegramMessage.id == message_id,
                TelegramSource.user_id == user_id,
            )
        )
        if message is None:
            raise AutomationValidationError("telegram_post_not_found")
        return await self._load_post_group(message.source, message)

    async def _load_post_group(
        self,
        source: TelegramSource,
        message: TelegramMessage,
    ) -> tuple[TelegramSource, list[TelegramMessage]]:
        statement = (
            select(TelegramMessage)
            .options(selectinload(TelegramMessage.media))
            .where(TelegramMessage.source_id == source.id)
        )
        if message.media_group_id:
            statement = statement.where(TelegramMessage.media_group_id == message.media_group_id)
        else:
            statement = statement.where(TelegramMessage.id == message.id)
        result = await self.session.execute(
            statement.order_by(TelegramMessage.telegram_message_id.asc())
        )
        messages = list(result.scalars().all())
        if not messages:
            raise AutomationValidationError("telegram_post_not_found")
        return source, messages

    @staticmethod
    def _post_data(source: TelegramSource, messages: list[TelegramMessage]) -> dict[str, Any]:
        content_type = content_type_for(messages)
        captions = [
            (message.caption or message.text or "").strip()
            for message in messages
            if (message.caption or message.text or "").strip()
        ]
        original_caption = "\n".join(captions)
        media = []
        ready = all(message.processing_status == "COMPLETED" for message in messages)
        for message in messages:
            for item in sorted(message.media, key=lambda row: (row.created_at, str(row.id))):
                if item.processing_status != "STORED" or not item.object_key:
                    ready = False
                    continue
                media.append(
                    {
                        "media_id": str(item.id),
                        "media_type": item.media_type,
                        "object_key": item.object_key,
                        "mime_type": item.mime_type,
                        "order": len(media),
                    }
                )
        return {
            "source_id": source.id,
            "source_title": source.title,
            "messages": messages,
            "source_post_key": source_post_key(source.id, messages),
            "source_message_id": messages[0].id,
            "content_type": content_type,
            "original_caption": original_caption,
            "content_text": original_caption,
            "post_date": messages[0].telegram_message_date.isoformat(),
            "media": media,
            "ready": ready,
            "source_active": source.is_active,
        }

    async def _matching_rules(
        self,
        user_id: UUID,
        rule_id: UUID | None = None,
    ) -> list[AutomationRule]:
        query = self._rule_query().where(
            AutomationRule.user_id == user_id,
            AutomationRule.deleted_at.is_(None),
        )
        if rule_id:
            query = query.where(AutomationRule.id == rule_id)
        else:
            query = query.where(AutomationRule.is_active.is_(True))
        result = await self.session.execute(
            query.order_by(
                AutomationRule.priority.desc(),
                AutomationRule.created_at.asc(),
                AutomationRule.id.asc(),
            )
        )
        rules = list(result.scalars().all())
        if rule_id and not rules:
            raise AutomationValidationError("rule_not_found")
        return rules

    def _destination_preview(
        self,
        destination: AutomationDestination,
        post: dict[str, Any],
    ) -> dict[str, Any]:
        account = destination.social_account
        content_type = post["content_type"]
        allowed, missing, reason = destination_eligibility(account, content_type)
        caption, tags = render_destination_content(
            destination,
            post["original_caption"],
            post["source_title"],
            post["post_date"],
        )
        return {
            "destination_id": str(destination.id),
            "social_account_id": str(account.id),
            "platform": account.platform.value,
            "account_name": account.account_name,
            "eligible": allowed and destination.is_enabled and post["source_active"],
            "is_enabled": destination.is_enabled,
            "reason": (
                "destination_disabled"
                if not destination.is_enabled
                else "telegram_source_inactive"
                if not post["source_active"]
                else reason
            ),
            "missing_permissions": missing,
            "caption": caption,
            "hashtags": tags,
        }

    async def dry_run(
        self,
        user_id: UUID,
        message_id: UUID,
        rule_id: UUID | None = None,
    ) -> dict[str, Any]:
        source, messages = await self._load_post(user_id, message_id)
        post = self._post_data(source, messages)
        ready = post["ready"] and source.is_active
        base_warnings: list[str] = []
        if not source.is_active:
            base_warnings.append("telegram_source_inactive")
        if not post["ready"]:
            base_warnings.append("telegram_post_media_not_ready")
        rules = await self._matching_rules(user_id, rule_id)
        items = []
        for rule in rules:
            matched, checks = condition_matches(
                rule.conditions,
                post["content_type"],
                source.id,
                post["content_text"],
            )
            warnings = list(base_warnings)
            destinations: list[dict[str, Any]] = []
            status = "NOT_MATCHED"
            if matched:
                destinations = [
                    self._destination_preview(destination, post)
                    for destination in rule.destinations
                ]
                intended_time = datetime.now(timezone.utc) + timedelta(
                    seconds=rule.publishing_delay_seconds
                )
                for destination in destinations:
                    destination["scheduled_at"] = intended_time.isoformat()
                    destination["job_status"] = (
                        "SCHEDULED" if rule.publishing_delay_seconds else "PENDING"
                    )
                warnings.extend(
                    f"{item['platform']}:{item['reason']}"
                    for item in destinations
                    if item["reason"]
                )
                if not rule.automatic_publishing:
                    status = "AUTOMATIC_PUBLISHING_DISABLED"
                elif not ready:
                    status = "NOT_READY"
                elif any(item["eligible"] for item in destinations):
                    status = "JOBS_WOULD_BE_CREATED"
                else:
                    status = "NO_ELIGIBLE_DESTINATIONS"
            items.append(
                {
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "status": status,
                    "matched": matched,
                    "matched_conditions": checks,
                    "destinations": destinations,
                    "warnings": list(dict.fromkeys(warnings)),
                }
            )
        return {
            "source_message_id": post["source_message_id"],
            "source_post_key": post["source_post_key"],
            "content_type": post["content_type"],
            "ready": ready,
            "items": items,
        }

    async def list_executions(
        self,
        user_id: UUID,
        limit: int,
        offset: int,
        rule_id: UUID | None = None,
        status_filter: str | None = None,
    ) -> tuple[list[AutomationExecution], int]:
        filters = [AutomationExecution.user_id == user_id]
        if rule_id:
            filters.append(AutomationExecution.automation_rule_id == rule_id)
        if status_filter:
            filters.append(AutomationExecution.status == status_filter)
        total = await self.session.scalar(
            select(func.count()).select_from(AutomationExecution).where(*filters)
        )
        result = await self.session.execute(
            select(AutomationExecution)
            .options(selectinload(AutomationExecution.automation_rule))
            .where(*filters)
            .order_by(AutomationExecution.created_at.desc(), AutomationExecution.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), int(total or 0)

    async def process_outbox(self, outbox_id: UUID) -> dict[str, Any]:
        event = await self.session.scalar(
            select(AutomationOutbox)
            .where(AutomationOutbox.id == outbox_id)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return {"status": "locked_or_missing"}
        if event.processed_at:
            return {"status": "duplicate"}
        if event.event_type != "TELEGRAM_POST_READY":
            return {"status": "wrong_event_type"}
        source = await self.session.get(TelegramSource, event.source_id)
        if source is None:
            event.processed_at = datetime.now(timezone.utc)
            event.last_error = "telegram_source_not_found"
            await self.session.commit()
            return {"status": "source_missing"}
        original = await self.session.get(TelegramMessage, event.message_id)
        if original is None:
            event.processed_at = datetime.now(timezone.utc)
            event.last_error = "telegram_message_not_found"
            await self.session.commit()
            return {"status": "message_missing"}
        _, messages = await self._load_post_group(source, original)
        post = self._post_data(source, messages)
        now = datetime.now(timezone.utc)
        aggregation_window = get_settings().telegram_album_aggregation_seconds
        newest_collected = max(message.collected_at for message in messages)
        if event.media_group_id and newest_collected + timedelta(seconds=aggregation_window) > now:
            event.available_at = newest_collected + timedelta(seconds=aggregation_window)
            event.last_enqueued_at = None
            await self.session.commit()
            return {"status": "waiting_for_album"}
        if any(message.processing_status in {"PENDING", "PROCESSING", "RETRYING"} for message in messages):
            event.available_at = now + timedelta(seconds=10)
            event.last_enqueued_at = None
            await self.session.commit()
            return {"status": "waiting_for_media"}
        if not post["ready"] or not source.is_active:
            event.processed_at = now
            event.last_error = (
                "telegram_source_inactive"
                if not source.is_active
                else "telegram_post_media_failed"
            )
            await self.session.commit()
            return {"status": "post_not_eligible"}

        rules = await self._matching_rules(source.user_id)
        created_jobs = 0
        for rule in rules:
            matched, checks = condition_matches(
                rule.conditions,
                post["content_type"],
                source.id,
                post["content_text"],
            )
            outcome: dict[str, Any] = {
                "jobs": [],
                "warnings": [],
                "priority": rule.priority,
            }
            execution_status = "NOT_MATCHED"
            if matched:
                execution_status = "MATCHED"
                if not rule.automatic_publishing:
                    execution_status = "AUTOMATIC_PUBLISHING_DISABLED"
                else:
                    for destination in rule.destinations:
                        preview = self._destination_preview(destination, post)
                        if not preview["eligible"]:
                            outcome["warnings"].append(
                                {
                                    "social_account_id": preview["social_account_id"],
                                    "platform": preview["platform"],
                                    "reason": preview["reason"],
                                    "missing_permissions": preview["missing_permissions"],
                                }
                            )
                            continue
                        scheduled_at = now + timedelta(seconds=rule.publishing_delay_seconds)
                        payload = {
                            "content_type": post["content_type"],
                            "caption": preview["caption"],
                            "hashtags": preview["hashtags"],
                            "media": post["media"],
                            "source_post_key": post["source_post_key"],
                            "source_message_ids": [str(item.id) for item in messages],
                            "source_channel": post["source_title"],
                        }
                        idempotency_key = hashlib.sha256(
                            f"{rule.id}:{post['source_post_key']}:{preview['social_account_id']}".encode()
                        ).hexdigest()
                        job = PublishingJob(
                            user_id=rule.user_id,
                            source_message_id=post["source_message_id"],
                            source_post_key=post["source_post_key"],
                            automation_rule_id=rule.id,
                            social_account_id=destination.social_account_id,
                            platform=preview["platform"],
                            content_payload=payload,
                            status=(
                                "AWAITING_APPROVAL"
                                if preview["platform"] == "TIKTOK"
                                else "SCHEDULED"
                                if rule.publishing_delay_seconds
                                else "PENDING"
                            ),
                            scheduled_at=scheduled_at,
                            idempotency_key=idempotency_key,
                        )
                        try:
                            async with self.session.begin_nested():
                                self.session.add(job)
                                await self.session.flush()
                        except IntegrityError:
                            existing = await self.session.scalar(
                                select(PublishingJob).where(
                                    PublishingJob.idempotency_key == idempotency_key
                                )
                            )
                            if existing is None:
                                outcome["warnings"].append(
                                    {
                                        "social_account_id": preview["social_account_id"],
                                        "platform": preview["platform"],
                                        "reason": "publishing_job_conflict",
                                    }
                                )
                                continue
                            outcome["jobs"].append(
                                {
                                    "publishing_job_id": str(existing.id),
                                    "social_account_id": preview["social_account_id"],
                                    "platform": preview["platform"],
                                    "status": existing.status,
                                    "scheduled_at": existing.scheduled_at.isoformat(),
                                    "duplicate": True,
                                }
                            )
                            continue
                        if job.status in {"PENDING", "SCHEDULED"}:
                            await add_publishing_job_event(
                                self.session,
                                job,
                                delay_seconds=rule.publishing_delay_seconds,
                            )
                        created_jobs += 1
                        outcome["jobs"].append(
                            {
                                "publishing_job_id": str(job.id),
                                "social_account_id": preview["social_account_id"],
                                "platform": preview["platform"],
                                "status": job.status,
                                "scheduled_at": scheduled_at.isoformat(),
                            }
                        )
                    if outcome["jobs"] and outcome["warnings"]:
                        execution_status = "PARTIAL"
                    elif outcome["jobs"]:
                        execution_status = "COMPLETED"
                    elif outcome["warnings"]:
                        execution_status = "SKIPPED"
                    else:
                        execution_status = "SKIPPED"

            execution = AutomationExecution(
                user_id=rule.user_id,
                automation_rule_id=rule.id,
                source_message_id=post["source_message_id"],
                source_post_key=post["source_post_key"],
                status=execution_status,
                matched_conditions=checks,
                result=outcome,
                started_at=now,
                completed_at=now,
            )
            self.session.add(execution)
        event.processed_at = now
        event.last_error = None
        await self.session.commit()
        return {"status": "processed", "jobs_created": created_jobs}


async def dispatch_pending_outbox(
    session: AsyncSession,
    lease_seconds: int = 120,
) -> list[tuple[UUID, int, str]]:
    now = datetime.now(timezone.utc)
    result = await session.execute(
        select(AutomationOutbox)
        .where(
            AutomationOutbox.processed_at.is_(None),
            AutomationOutbox.available_at <= now,
            (
                AutomationOutbox.last_enqueued_at.is_(None)
                | (AutomationOutbox.last_enqueued_at <= now - timedelta(seconds=lease_seconds))
            ),
        )
        .order_by(AutomationOutbox.available_at.asc(), AutomationOutbox.created_at.asc())
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    events = list(result.scalars().all())
    enqueued: list[tuple[UUID, int, str]] = []
    for event in events:
        event.last_enqueued_at = now
        event.attempt_count += 1
        enqueued.append((event.id, event.attempt_count, event.event_type))
    await session.commit()
    return enqueued


def platform_content_types() -> dict[str, list[str]]:
    return {
        platform: sorted(content_types)
        for platform, content_types in PLATFORM_CONTENT_TYPES.items()
    }


def required_permissions_by_platform() -> dict[str, dict[str, list[str]]]:
    return REQUIRED_PUBLISH_PERMISSIONS
