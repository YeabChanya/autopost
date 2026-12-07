import math
from typing import Any
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.core.encryption import decrypt_social_secret, encrypt_social_secret
from app.services.publishing.base import BaseSocialPublisher, request_json
from app.services.publishing.media import public_media_url
from app.services.publishing.streaming import file_chunks
from app.services.publishing.types import PublishingError, PublishingOutcome

TIKTOK_API = "https://open.tiktokapis.com"
MIN_CHUNK_SIZE = 5 * 1024 * 1024
MAX_CHUNK_SIZE = 64 * 1024 * 1024


class TikTokPublisher(BaseSocialPublisher):
    platform = "TIKTOK"
    supported_content_types = frozenset({"PHOTO", "ALBUM", "VIDEO"})
    required_scopes = frozenset({"user.info.basic", "video.publish"})

    def validate_content(self) -> None:
        super().validate_content()
        if not self.context.job.content_payload.get("tiktok_options"):
            raise PublishingError("tiktok_user_approval_required")
        options = self.context.job.content_payload["tiktok_options"]
        if not options.get("user_consented"):
            raise PublishingError("tiktok_user_approval_required")
        if not isinstance(options.get("privacy_level"), str):
            raise PublishingError("tiktok_privacy_level_required")

    async def get_creator_info(self, client: httpx.AsyncClient) -> dict[str, Any]:
        _, payload = await request_json(
            client,
            "POST",
            f"{TIKTOK_API}/v2/post/publish/creator_info/query/",
            headers={"Authorization": f"Bearer {self.context.access_token}"},
            json={},
        )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise PublishingError("provider_response_invalid")
        privacy_levels = data.get("privacy_level_options")
        if not isinstance(privacy_levels, list) or not all(
            isinstance(level, str) for level in privacy_levels
        ):
            raise PublishingError("provider_response_invalid")
        return data

    async def upload_media(self, client: httpx.AsyncClient) -> dict[str, Any]:
        self.validate_content()
        options = self.context.job.content_payload["tiktok_options"]
        creator = await self.get_creator_info(client)
        privacy = options["privacy_level"]
        if privacy not in creator["privacy_level_options"]:
            raise PublishingError("tiktok_privacy_level_unavailable", unsupported=True)
        content_type = self.context.job.content_payload["content_type"]
        caption = str(self.context.job.content_payload.get("caption") or "")
        if content_type in {"PHOTO", "ALBUM"}:
            self.validate_media_count(1, 35)
            if self._utf16_length(caption) > 4000:
                raise PublishingError("tiktok_caption_too_long", unsupported=True)
            urls: list[str] = []
            for asset in self.context.media:
                if asset.media_type != "PHOTO" or asset.mime_type not in {
                    "image/jpeg",
                    "image/webp",
                }:
                    raise PublishingError("tiktok_photo_format_unsupported", unsupported=True)
                if asset.size > 20 * 1024 * 1024:
                    raise PublishingError("tiktok_photo_size_exceeded", unsupported=True)
                urls.append(public_media_url(self.context.settings, asset.object_key))
            result = await self._initialize_photo(client, caption, privacy, urls, options)
            return {"kind": "photo", "publish_id": result}

        self.validate_media_count(1, 1)
        asset = self.context.media[0]
        if asset.media_type != "VIDEO" or asset.mime_type not in {
            "video/mp4",
            "video/quicktime",
        }:
            raise PublishingError("tiktok_video_format_unsupported", unsupported=True)
        if self._utf16_length(caption) > 2200:
            raise PublishingError("tiktok_caption_too_long", unsupported=True)
        if asset.size > 4 * 1024 * 1024 * 1024:
            raise PublishingError("tiktok_video_size_exceeded", unsupported=True)
        duration = asset.metadata.get("duration")
        if isinstance(duration, (int, float)) and duration > creator.get(
            "max_video_post_duration_sec",
            float("inf"),
        ):
            raise PublishingError("tiktok_video_duration_exceeded", unsupported=True)
        publish_id, upload_url = await self._initialize_video(
            client,
            asset.size,
            caption,
            privacy,
            options,
        )
        if not self._trusted_upload_url(upload_url):
            raise PublishingError("provider_upload_url_invalid")
        return {
            "kind": "video",
            "publish_id": publish_id,
            "upload_url_encrypted": encrypt_social_secret(upload_url),
            "uploaded_bytes": 0,
            "media_size": asset.size,
            "media_id": asset.media_id,
        }

    async def publish_post(self, client: httpx.AsyncClient) -> PublishingOutcome:
        self.validate_account()
        media = await self.upload_media(client)
        if media["kind"] == "video":
            asset = self.context.media[0]
            try:
                await self._upload_video(
                    client,
                    asset.path,
                    asset.size,
                    asset.mime_type,
                    media["upload_url_encrypted"],
                    0,
                )
            except PublishingError as exc:
                if exc.ambiguous or exc.retryable:
                    return PublishingOutcome(
                        status="PROCESSING",
                        provider_processing_id=media["publish_id"],
                        provider_processing_data={
                            "stage": "video_upload",
                            "upload_url_encrypted": media["upload_url_encrypted"],
                            "media_size": asset.size,
                            "media_id": asset.media_id,
                        },
                        log_message="TikTok upload needs safe status reconciliation",
                    )
                raise
        return PublishingOutcome(
            status="PROCESSING",
            provider_processing_id=media["publish_id"],
            provider_processing_data={"stage": "status"},
            log_message="TikTok accepted the post and is processing it",
        )

    async def get_publish_status(
        self,
        client: httpx.AsyncClient,
        processing_id: str,
        processing_data: dict[str, Any],
    ) -> PublishingOutcome:
        status_data = await self._fetch_status(client, processing_id)
        state = status_data.get("status")
        if state == "FAILED":
            raise PublishingError("tiktok_post_failed")
        if state == "PUBLISH_COMPLETE":
            published_ids = status_data.get("publicaly_available_post_id") or []
            external_id = str(published_ids[0]) if published_ids else None
            return PublishingOutcome(
                status="PUBLISHED",
                external_post_id=external_id,
                external_post_url=(
                    f"https://www.tiktok.com/@{self.context.account.username}/video/{external_id}"
                    if external_id and self.context.account.username
                    else None
                ),
                provider_processing_id=processing_id,
                log_message="TikTok confirmed the post was published",
            )
        if state not in {"PROCESSING_UPLOAD", "PROCESSING_DOWNLOAD", "SEND_TO_USER_INBOX"}:
            raise PublishingError("provider_response_invalid")

        if processing_data.get("stage") == "video_upload":
            upload_url_encrypted = processing_data.get("upload_url_encrypted")
            media_id = processing_data.get("media_id")
            size = processing_data.get("media_size")
            if not isinstance(upload_url_encrypted, str) or not isinstance(size, int):
                raise PublishingError("provider_processing_state_invalid")
            asset = next((item for item in self.context.media if item.media_id == media_id), None)
            if asset is None:
                raise PublishingError("source_media_reference_invalid")
            uploaded = status_data.get("uploaded_bytes", 0)
            if not isinstance(uploaded, int) or uploaded < 0 or uploaded > size:
                raise PublishingError("provider_response_invalid")
            if uploaded < size:
                await self._upload_video(
                    client,
                    asset.path,
                    size,
                    asset.mime_type,
                    upload_url_encrypted,
                    uploaded,
                )
                return PublishingOutcome(
                    status="PROCESSING",
                    provider_processing_id=processing_id,
                    provider_processing_data={"stage": "status"},
                    log_message="TikTok video upload resumed",
                )
        return PublishingOutcome(
            status="PROCESSING",
            provider_processing_id=processing_id,
            provider_processing_data={"stage": "status"},
            log_message="TikTok is still processing the post",
        )

    async def _initialize_photo(
        self,
        client: httpx.AsyncClient,
        caption: str,
        privacy: str,
        image_urls: list[str],
        options: dict[str, Any],
    ) -> str:
        title = self._truncate_utf16(caption, 90)
        body = {
            "post_info": {
                "title": title,
                "description": caption,
                "privacy_level": privacy,
                "disable_comment": bool(options.get("disable_comment", False)),
                "auto_add_music": bool(options.get("auto_add_music", False)),
                "brand_content_toggle": bool(options.get("brand_content_toggle", False)),
                "brand_organic_toggle": bool(options.get("brand_organic_toggle", False)),
                "is_aigc": bool(options.get("is_aigc", False)),
            },
            "source_info": {
                "source": "PULL_FROM_URL",
                "photo_cover_index": 0,
                "photo_images": image_urls,
            },
            "post_mode": "DIRECT_POST",
            "media_type": "PHOTO",
        }
        _, payload = await request_json(
            client,
            "POST",
            f"{TIKTOK_API}/v2/post/publish/content/init/",
            headers={"Authorization": f"Bearer {self.context.access_token}"},
            json=body,
            ambiguous_on_timeout=True,
        )
        return self._publish_id(payload)

    async def _initialize_video(
        self,
        client: httpx.AsyncClient,
        size: int,
        caption: str,
        privacy: str,
        options: dict[str, Any],
    ) -> tuple[str, str]:
        planned_chunks = max(1, math.ceil(size / MAX_CHUNK_SIZE))
        chunk_size = max(1, size // planned_chunks)
        total_chunks = max(1, size // chunk_size)
        if total_chunks > 1000 or (
            size >= MIN_CHUNK_SIZE
            and not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE
        ):
            raise PublishingError("tiktok_video_chunk_plan_unsupported", unsupported=True)
        body = {
            "post_info": {
                "title": caption[:2200],
                "privacy_level": privacy,
                "disable_comment": bool(options.get("disable_comment", False)),
                "disable_duet": bool(options.get("disable_duet", False)),
                "disable_stitch": bool(options.get("disable_stitch", False)),
                "brand_content_toggle": bool(options.get("brand_content_toggle", False)),
                "brand_organic_toggle": bool(options.get("brand_organic_toggle", False)),
                "is_aigc": bool(options.get("is_aigc", False)),
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunks,
            },
        }
        _, payload = await request_json(
            client,
            "POST",
            f"{TIKTOK_API}/v2/post/publish/video/init/",
            headers={"Authorization": f"Bearer {self.context.access_token}"},
            json=body,
            ambiguous_on_timeout=True,
        )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise PublishingError("provider_response_invalid", ambiguous=True)
        publish_id = data.get("publish_id")
        upload_url = data.get("upload_url")
        if not isinstance(publish_id, str) or not isinstance(upload_url, str):
            raise PublishingError("provider_response_invalid", ambiguous=True)
        return publish_id, upload_url

    async def _upload_video(
        self,
        client: httpx.AsyncClient,
        path: Path,
        size: int,
        mime_type: str,
        encrypted_upload_url: str,
        offset: int,
    ) -> None:
        upload_url = decrypt_social_secret(encrypted_upload_url)
        if not self._trusted_upload_url(upload_url):
            raise PublishingError("provider_upload_url_invalid")
        planned_chunks = max(1, math.ceil(size / MAX_CHUNK_SIZE))
        chunk_size = max(1, size // planned_chunks)
        total_chunks = max(1, size // chunk_size)
        if total_chunks > 1000 or (
            size >= MIN_CHUNK_SIZE
            and not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE
        ):
            raise PublishingError("tiktok_video_chunk_plan_unsupported", unsupported=True)
        while offset < size:
            remaining = size - offset
            current_size = min(chunk_size, remaining)
            if remaining > chunk_size and remaining - chunk_size < MIN_CHUNK_SIZE:
                current_size = remaining
            end = offset + current_size - 1
            try:
                response = await client.put(
                    upload_url,
                    headers={
                        "Content-Type": mime_type,
                        "Content-Length": str(current_size),
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    },
                    content=file_chunks(
                        path,
                        start=offset,
                        length=current_size,
                    ),
                )
            except (httpx.TimeoutException, httpx.NetworkError):
                raise PublishingError("tiktok_upload_result_ambiguous", ambiguous=True) from None
            if response.status_code not in {201, 206}:
                if response.status_code >= 500 or response.status_code == 429:
                    raise PublishingError("tiktok_upload_temporarily_unavailable", retryable=True)
                raise PublishingError("tiktok_upload_failed")
            offset += current_size

    async def _fetch_status(
        self,
        client: httpx.AsyncClient,
        publish_id: str,
    ) -> dict[str, Any]:
        _, payload = await request_json(
            client,
            "POST",
            f"{TIKTOK_API}/v2/post/publish/status/fetch/",
            headers={"Authorization": f"Bearer {self.context.access_token}"},
            json={"publish_id": publish_id},
        )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise PublishingError("provider_response_invalid")
        return data

    @staticmethod
    def _publish_id(payload: dict[str, Any]) -> str:
        data = payload.get("data")
        publish_id = data.get("publish_id") if isinstance(data, dict) else None
        if not isinstance(publish_id, str) or not publish_id:
            raise PublishingError("provider_response_invalid", ambiguous=True)
        return publish_id

    @staticmethod
    def _trusted_upload_url(value: str) -> bool:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").casefold()
        return (
            parsed.scheme == "https"
            and parsed.username is None
            and parsed.password is None
            and (host == "tiktokapis.com" or host.endswith(".tiktokapis.com"))
        )

    @staticmethod
    def _utf16_length(value: str) -> int:
        return len(value.encode("utf-16-le")) // 2

    @classmethod
    def _truncate_utf16(cls, value: str, maximum: int) -> str:
        result: list[str] = []
        units = 0
        for character in value:
            width = cls._utf16_length(character)
            if units + width > maximum:
                break
            result.append(character)
            units += width
        return "".join(result)
