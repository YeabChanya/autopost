import asyncio
import ipaddress
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from minio import Minio
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.models.automation import PublishingJob
from app.models.telegram import TelegramMedia, TelegramMessage, TelegramSource
from app.services.publishing.types import MediaAsset, PublishingError


def _detected_mime(path: Path, declared_mime: str | None) -> str:
    with path.open("rb") as file:
        header = file.read(16)
    if header.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
    elif header.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        detected = "image/webp"
    elif len(header) >= 12 and header[4:8] == b"ftyp":
        if header[8:12] == b"qt  ":
            detected = "video/quicktime"
        else:
            detected = "video/mp4"
    else:
        raise PublishingError("media_content_type_invalid", unsupported=True)
    if detected and declared_mime and declared_mime.split(";", 1)[0].strip().lower() != detected:
        raise PublishingError("media_content_type_mismatch", unsupported=True)
    return detected


def _public_minio_client(settings: Settings) -> Minio:
    parsed = urlsplit(settings.minio_public_endpoint.strip())
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise PublishingError("public_media_url_not_configured", unsupported=True)
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        address = None
    if parsed.hostname.casefold() == "localhost" or (
        address is not None and (address.is_private or address.is_loopback or address.is_link_local)
    ):
        raise PublishingError("public_media_url_not_configured", unsupported=True)
    endpoint = parsed.hostname
    if parsed.port:
        endpoint = f"{endpoint}:{parsed.port}"
    return Minio(
        endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=True,
        region="us-east-1",
    )


def public_media_url(settings: Settings, object_key: str) -> str:
    client = _public_minio_client(settings)
    try:
        return client.presigned_get_object(
            settings.minio_bucket_original,
            object_key,
            expires=timedelta(hours=4),
        )
    except Exception as exc:
        raise PublishingError("public_media_url_unavailable", retryable=True) from exc


async def load_job_media(
    session,
    job: PublishingJob,
    settings: Settings,
    temporary_directory: str,
) -> list[MediaAsset]:
    content_type = job.content_payload.get("content_type")
    media_payload = job.content_payload.get("media") or []
    if content_type == "TEXT":
        if media_payload:
            raise PublishingError("text_job_contains_media")
        return []
    if not isinstance(media_payload, list) or not media_payload:
        raise PublishingError("publishing_media_missing", unsupported=True)

    raw_message_ids = job.content_payload.get("source_message_ids") or []
    try:
        message_ids = [UUID(value) for value in raw_message_ids]
    except (ValueError, TypeError, AttributeError):
        raise PublishingError("source_post_reference_invalid") from None
    if not message_ids and job.source_message_id:
        message_ids = [job.source_message_id]
    if not message_ids or len(set(message_ids)) != len(message_ids):
        raise PublishingError("source_post_reference_invalid")

    message_result = await session.execute(
        select(TelegramMessage)
        .join(TelegramSource, TelegramSource.id == TelegramMessage.source_id)
        .options(selectinload(TelegramMessage.media))
        .where(
            TelegramMessage.id.in_(message_ids),
            TelegramSource.user_id == job.user_id,
        )
        .order_by(TelegramMessage.telegram_message_id.asc())
    )
    messages = list(message_result.scalars().all())
    if len(messages) != len(message_ids):
        raise PublishingError("source_post_not_found")
    source_ids = {message.source_id for message in messages}
    if len(source_ids) != 1:
        raise PublishingError("source_post_reference_invalid")
    source_id = next(iter(source_ids))
    expected_post_key = (
        f"{source_id}:album:{messages[0].media_group_id}"
        if messages[0].media_group_id
        else f"{source_id}:message:{messages[0].id}"
    )
    if expected_post_key != job.source_post_key:
        raise PublishingError("source_post_reference_invalid")
    if any(message.processing_status != "COMPLETED" for message in messages):
        raise PublishingError("source_media_not_ready", retryable=True)

    database_media: dict[str, TelegramMedia] = {}
    for message in messages:
        for item in sorted(message.media, key=lambda row: (row.created_at, str(row.id))):
            database_media[str(item.id)] = item
    if set(database_media) != {
        str(item.get("media_id"))
        for item in media_payload
        if isinstance(item, dict)
    }:
        raise PublishingError("source_media_reference_invalid")

    ordered_payload = sorted(media_payload, key=lambda item: int(item.get("order", 0)))
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    assets: list[MediaAsset] = []
    for item in ordered_payload:
        media = database_media[str(item["media_id"])]
        if (
            media.processing_status != "STORED"
            or not media.object_key
            or media.object_key != item.get("object_key")
            or re.search(r"(^|[\\/])\.\.([\\/]|$)", media.object_key)
            or media.object_key.startswith(("/", "\\"))
        ):
            raise PublishingError("source_media_reference_invalid")
        try:
            path = await asyncio.to_thread(
                _download_object,
                client,
                settings.minio_bucket_original,
                media.object_key,
                Path(temporary_directory) / f"{media.id}.media",
                settings.telegram_media_max_bytes,
            )
        except PublishingError:
            raise
        except Exception as exc:
            raise PublishingError("media_storage_unavailable", retryable=True) from exc
        mime_type = _detected_mime(path, media.mime_type)
        assets.append(
            MediaAsset(
                media_id=str(media.id),
                object_key=media.object_key,
                media_type=media.media_type.upper(),
                mime_type=mime_type,
                size=path.stat().st_size,
                path=path,
                metadata=media.metadata_json or {},
            )
        )
    return assets


def _download_object(
    client: Minio,
    bucket: str,
    object_key: str,
    destination: Path,
    maximum_size: int,
) -> Path:
    response = client.get_object(bucket, object_key)
    size = 0
    try:
        with destination.open("wb") as file:
            for chunk in response.stream(1024 * 1024):
                size += len(chunk)
                if size > maximum_size:
                    raise PublishingError("media_size_limit_exceeded", unsupported=True)
                file.write(chunk)
    finally:
        response.close()
        response.release_conn()
    if size == 0:
        destination.unlink(missing_ok=True)
        raise PublishingError("media_file_empty", unsupported=True)
    return destination
