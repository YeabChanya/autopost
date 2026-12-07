import asyncio
import mimetypes
from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID

from minio import Minio
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.encryption import decrypt_secret
from app.integrations.telegram.client import TelegramApiError, TelegramClient
from app.models.telegram import (
    TelegramBot,
    TelegramMedia,
    TelegramMessage,
    TelegramSource,
    TelegramUpdate,
)
from app.services.automation.service import add_post_ready_event
from app.services.telegram.service import TelegramService
from app.workers.celery_app import celery_app


def _extract_message(payload: dict) -> dict | None:
    for key in ("message", "edited_message", "channel_post", "edited_channel_post"):
        if key in payload:
            return payload[key]
    return None


def _message_type(message: dict) -> str:
    if "photo" in message:
        return "PHOTO"
    if "video" in message:
        return "VIDEO"
    if "document" in message:
        return "DOCUMENT"
    if "audio" in message:
        return "AUDIO"
    if "voice" in message:
        return "VOICE"
    if "text" in message:
        return "TEXT"
    return "UNSUPPORTED"


def _extract_media(message: dict) -> list[dict]:
    media = []
    if "photo" in message:
        photo = message["photo"][-1]
        media.append({
            "telegram_file_id": photo["file_id"],
            "telegram_file_unique_id": photo["file_unique_id"],
            "file_name": None,
            "mime_type": "image/jpeg",
            "file_size": photo.get("file_size"),
            "media_type": "PHOTO",
            "metadata": {
                "width": photo.get("width"),
                "height": photo.get("height"),
            },
        })
    for key, media_type in (
        ("video", "VIDEO"),
        ("document", "DOCUMENT"),
        ("audio", "AUDIO"),
        ("voice", "VOICE"),
    ):
        item = message.get(key)
        if not item:
            continue
        file_name = item.get("file_name")
        mime_type = item.get("mime_type")
        if not mime_type and file_name:
            mime_type = mimetypes.guess_type(file_name)[0]
        media.append({
            "telegram_file_id": item["file_id"],
            "telegram_file_unique_id": item["file_unique_id"],
            "file_name": file_name,
            "mime_type": mime_type,
            "file_size": item.get("file_size"),
            "media_type": media_type,
            "metadata": {k: v for k, v in item.items() if k not in ("file_id", "file_unique_id")},
        })
    return media


@celery_app.task(
    name="app.telegram.process_update",
    bind=True,
    autoretry_for=(TelegramApiError,),
    retry_backoff=True,
    retry_backoff_max=900,
    retry_jitter=True,
    max_retries=5,
)
def process_telegram_update(self, update_record_id: str, payload: dict) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            update_record = await session.scalar(
                select(TelegramUpdate).where(TelegramUpdate.id == UUID(update_record_id))
            )
            if update_record is None:
                return {"status": "ignored"}
            update_record.attempt_count += 1
            update_record.processing_status = "PROCESSING"
            await session.commit()

            bot = await session.scalar(
                select(TelegramBot).where(TelegramBot.id == update_record.bot_id)
            )
            message = _extract_message(payload)
            if bot is None or message is None:
                update_record.processing_status = "COMPLETED"
                await session.commit()
                return {"status": "ignored"}

            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            if not isinstance(chat_id, int):
                update_record.processing_status = "COMPLETED"
                await session.commit()
                return {"status": "ignored"}
            source = await session.scalar(
                select(TelegramSource).where(
                    TelegramSource.bot_id == bot.id,
                    TelegramSource.telegram_chat_id == chat_id,
                )
            )
            if source is None or not source.is_active:
                update_record.processing_status = "COMPLETED"
                await session.commit()
                return {"status": "ignored"}

            message_id = message.get("message_id")
            if not isinstance(message_id, int):
                update_record.processing_status = "FAILED"
                update_record.processing_error = "Telegram update did not contain a message ID"
                await session.commit()
                return {"status": "failed"}

            date_value = message.get("date")
            try:
                message_date = datetime.fromtimestamp(int(date_value), tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                message_date = datetime.now(timezone.utc)

            collected_at = datetime.now(timezone.utc)
            existing = await session.scalar(
                select(TelegramMessage).where(
                    TelegramMessage.source_id == source.id,
                    TelegramMessage.telegram_message_id == message_id,
                )
            )
            if existing:
                existing.telegram_update_id = int(payload["update_id"])
                existing.message_type = _message_type(message)
                existing.text = message.get("text")
                existing.caption = message.get("caption")
                existing.media_group_id = message.get("media_group_id")
                existing.media_metadata = message
                existing.telegram_message_date = message_date
                existing.processing_status = "PENDING"
                existing.processing_error = None
                collected_message = existing
            else:
                collected_message = TelegramMessage(
                    source_id=source.id,
                    telegram_message_id=message_id,
                    telegram_update_id=int(payload["update_id"]),
                    message_type=_message_type(message),
                    text=message.get("text"),
                    caption=message.get("caption"),
                    media_group_id=message.get("media_group_id"),
                    media_metadata=message,
                    telegram_message_date=message_date,
                    collected_at=collected_at,
                    processing_status="PENDING",
                )
                session.add(collected_message)
                await session.flush()

            for media_item in _extract_media(message):
                existing_media = await session.scalar(
                    select(TelegramMedia).where(
                        TelegramMedia.message_id == collected_message.id,
                        TelegramMedia.telegram_file_id == media_item["telegram_file_id"],
                    )
                )
                if existing_media:
                    continue
                media = TelegramMedia(
                    message_id=collected_message.id,
                    telegram_file_id=media_item["telegram_file_id"],
                    telegram_file_unique_id=media_item["telegram_file_unique_id"],
                    file_name=media_item["file_name"],
                    mime_type=media_item["mime_type"],
                    file_size=media_item["file_size"],
                    media_type=media_item["media_type"],
                    metadata_json=media_item["metadata"],
                    processing_status="PENDING",
                )
                session.add(media)

            source.last_message_at = message_date
            media_items = _extract_media(message)
            if media_items:
                await session.flush()
                media_statuses = await session.execute(
                    select(TelegramMedia.processing_status).where(
                        TelegramMedia.message_id == collected_message.id
                    )
                )
                statuses = list(media_statuses.scalars().all())
                if statuses and all(item == "STORED" for item in statuses):
                    collected_message.processing_status = "COMPLETED"
                elif any(item == "FAILED" for item in statuses):
                    collected_message.processing_status = "FAILED"
                else:
                    collected_message.processing_status = "PENDING"
            else:
                collected_message.processing_status = "COMPLETED"
            update_record.processing_status = "COMPLETED"
            update_record.processing_error = None
            if collected_message.processing_status == "COMPLETED":
                await add_post_ready_event(session, collected_message)
            await session.commit()

            media_records = await session.execute(
                select(TelegramMedia)
                .where(
                    TelegramMedia.message_id == collected_message.id,
                    TelegramMedia.processing_status == "PENDING",
                )
            )
            for media in media_records.scalars().all():
                process_telegram_media.delay(str(media.id))
            return {"status": "processed"}

    try:
        return asyncio.run(run())
    except IntegrityError:
        return {"status": "duplicate"}
    except Exception as exc:
        try:
            asyncio.run(_mark_update_failed(update_record_id, str(exc)))
        except Exception:
            pass
        raise


async def _mark_update_failed(update_record_id: str, error: str) -> None:
    async with SessionFactory() as session:
        update_record = await session.scalar(
            select(TelegramUpdate).where(TelegramUpdate.id == UUID(update_record_id))
        )
        if update_record:
            update_record.processing_status = "FAILED"
            update_record.processing_error = error[:2000]
            await session.commit()


async def _refresh_message_media_status(session, media: TelegramMedia) -> None:
    statuses = await session.execute(
        select(TelegramMedia.processing_status).where(TelegramMedia.message_id == media.message_id)
    )
    all_statuses = list(statuses.scalars().all())
    if all_statuses and all(status == "STORED" for status in all_statuses):
        media.message.processing_status = "COMPLETED"
    elif all_statuses and all(status in {"STORED", "FAILED"} for status in all_statuses):
        media.message.processing_status = "FAILED"
    elif all_statuses and any(status in {"RETRYING", "PENDING"} for status in all_statuses):
        media.message.processing_status = "PENDING"


@celery_app.task(
    name="app.telegram.process_media",
    bind=True,
    max_retries=5,
    retry_backoff=True,
    retry_backoff_max=900,
    retry_jitter=True,
)
def process_telegram_media(self, media_id: str) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            media = await session.scalar(
                select(TelegramMedia)
                .options(
                    selectinload(TelegramMedia.message)
                    .selectinload(TelegramMessage.source)
                    .selectinload(TelegramSource.bot)
                )
                .where(TelegramMedia.id == UUID(media_id))
            )
            if media is None:
                return {"status": "ignored"}
            settings = get_settings()
            if media.file_size and media.file_size > settings.telegram_media_max_bytes:
                media.processing_status = "FAILED"
                media.processing_error = "Telegram file exceeds configured size limit"
                await session.flush()
                await _refresh_message_media_status(session, media)
                await session.commit()
                return {"status": "failed"}
            try:
                bot = media.message.source.bot
                token = decrypt_secret(bot.encrypted_token)
                client = TelegramClient(token)
                file_info = await client.get_file(media.telegram_file_id)
                file_path = file_info.get("file_path")
                if not file_path:
                    raise TelegramApiError("Telegram did not provide a file path", permanent=True)
                content, actual_size = await client.download_file(file_path)
                if actual_size > settings.telegram_media_max_bytes:
                    media.processing_status = "FAILED"
                    media.processing_error = "Downloaded file exceeds configured size limit"
                    await session.flush()
                    await _refresh_message_media_status(session, media)
                    await session.commit()
                    return {"status": "failed"}
                extension = file_path.rsplit(".", 1)[-1] if "." in file_path else "bin"
                object_key = (
                    f"users/{bot.user_id}/posts/{media.message.id}/media/"
                    f"{media.id}.{extension.lower()}"
                )
                minio = Minio(
                    settings.minio_endpoint,
                    access_key=settings.minio_access_key,
                    secret_key=settings.minio_secret_key,
                    secure=settings.minio_secure,
                )
                if not minio.bucket_exists(settings.minio_bucket_original):
                    minio.make_bucket(settings.minio_bucket_original)
                minio.put_object(
                    settings.minio_bucket_original,
                    object_key,
                    BytesIO(content),
                    length=len(content),
                    content_type=media.mime_type or "application/octet-stream",
                )
                media.object_key = object_key
                media.file_size = actual_size
                media.processing_status = "STORED"
                media.processing_error = None
                await session.flush()
                await _refresh_message_media_status(session, media)
                if media.message.processing_status == "COMPLETED":
                    await add_post_ready_event(session, media.message)
                await session.commit()
                return {"status": "stored"}
            except TelegramApiError as exc:
                media.processing_status = "FAILED" if exc.permanent else "RETRYING"
                media.processing_error = str(exc)
                await session.flush()
                await _refresh_message_media_status(session, media)
                await session.commit()
                if exc.permanent:
                    return {"status": "failed"}
                raise
            except Exception as exc:
                media.processing_status = "RETRYING"
                media.processing_error = str(exc)[:2000]
                await session.flush()
                await _refresh_message_media_status(session, media)
                await session.commit()
                raise

    try:
        return asyncio.run(run())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** min(self.request.retries, 6))


@celery_app.task(name="app.telegram.verify_bot", bind=True, max_retries=3, retry_backoff=True)
def verify_telegram_bot(self, bot_id: str) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            bot = await session.scalar(
                select(TelegramBot).where(TelegramBot.id == UUID(bot_id))
            )
            if bot is None:
                return {"status": "ignored"}
            await TelegramService(session).verify_bot(bot)
            await session.refresh(bot)
            return {"status": "verified" if bot.is_verified else "failed"}

    try:
        return asyncio.run(run())
    except Exception as exc:
        raise self.retry(exc=exc)


@celery_app.task(name="app.telegram.register_webhook", bind=True, max_retries=3, retry_backoff=True)
def register_telegram_webhook(self, bot_id: str) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            bot = await session.scalar(
                select(TelegramBot).where(TelegramBot.id == UUID(bot_id))
            )
            if bot is None:
                return {"status": "ignored"}
            try:
                await TelegramService(session).register_webhook(bot)
            except Exception:
                return {"status": "failed"}
            return {"status": "registered"}

    try:
        return asyncio.run(run())
    except Exception as exc:
        raise self.retry(exc=exc)


@celery_app.task(name="app.telegram.check_connection")
def check_telegram_connection(bot_id: str) -> dict[str, str]:
    async def run() -> dict[str, str]:
        async with SessionFactory() as session:
            bot = await session.scalar(
                select(TelegramBot).where(TelegramBot.id == UUID(bot_id))
            )
            if bot is None:
                return {"status": "ignored"}
            await TelegramService(session).verify_bot(bot)
            await session.refresh(bot)
            return {"status": bot.connection_status}

    return asyncio.run(run())
