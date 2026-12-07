import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.services.publishing.base import BaseSocialPublisher, request_json
from app.services.publishing.streaming import file_chunks
from app.services.publishing.types import PublishingError, PublishingOutcome

YOUTUBE_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3"
UPLOAD_CHUNK_SIZE = 8 * 1024 * 1024


class YouTubePublisher(BaseSocialPublisher):
    platform = "YOUTUBE"
    supported_content_types = frozenset({"VIDEO"})
    required_scopes = frozenset({"https://www.googleapis.com/auth/youtube.upload"})

    def validate_content(self) -> None:
        super().validate_content()
        self.validate_media_count(1, 1)
        asset = self.context.media[0]
        if asset.media_type != "VIDEO" or asset.mime_type not in {
            "video/mp4",
            "video/quicktime",
        }:
            raise PublishingError("youtube_video_format_unsupported", unsupported=True)

    async def upload_media(self, client: httpx.AsyncClient) -> dict[str, Any]:
        self.validate_content()
        asset = self.context.media[0]
        title, description = self._metadata()
        if not title:
            raise PublishingError("youtube_title_required", unsupported=True)
        metadata = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": self._tags(),
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": "private",
            },
        }
        try:
            response = await client.post(
                f"{YOUTUBE_UPLOAD_URL}?uploadType=resumable&part=snippet,status",
                headers={
                    "Authorization": f"Bearer {self.context.access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(asset.size),
                    "X-Upload-Content-Type": asset.mime_type,
                },
                json=metadata,
            )
        except httpx.TimeoutException:
            raise PublishingError(
                "youtube_upload_session_result_ambiguous",
                ambiguous=True,
            ) from None
        except httpx.NetworkError:
            raise PublishingError(
                "youtube_upload_session_result_ambiguous",
                ambiguous=True,
            ) from None
        if response.status_code != 200:
            raise self._upload_error(response.status_code, response)
        upload_url = response.headers.get("Location")
        if not upload_url or not self._trusted_upload_url(upload_url):
            raise PublishingError("youtube_upload_url_invalid")
        return {
            "upload_url": upload_url,
            "size": asset.size,
            "mime_type": asset.mime_type,
            "media_id": asset.media_id,
        }

    async def publish_post(self, client: httpx.AsyncClient) -> PublishingOutcome:
        self.validate_account()
        upload = await self.upload_media(client)
        asset = self.context.media[0]
        video_id = await self._upload_resumable(
            client,
            upload["upload_url"],
            asset.path,
            asset.size,
            asset.mime_type,
        )
        return PublishingOutcome(
            status="PROCESSING",
            external_post_id=video_id,
            external_post_url=f"https://www.youtube.com/watch?v={video_id}",
            provider_processing_id=video_id,
            provider_processing_data={"stage": "youtube_processing"},
            log_message="YouTube accepted the video upload; processing is pending",
        )

    async def get_publish_status(
        self,
        client: httpx.AsyncClient,
        processing_id: str,
        processing_data: dict[str, Any],
    ) -> PublishingOutcome:
        _, payload = await request_json(
            client,
            "GET",
            f"{YOUTUBE_API_URL}/videos",
            params={
                "part": "processingDetails,status",
                "id": processing_id,
            },
            headers={"Authorization": f"Bearer {self.context.access_token}"},
        )
        items = payload.get("items")
        if not isinstance(items, list):
            raise PublishingError("provider_response_invalid")
        if not items:
            return PublishingOutcome(
                status="PROCESSING",
                external_post_id=processing_id,
                external_post_url=f"https://www.youtube.com/watch?v={processing_id}",
                provider_processing_id=processing_id,
                provider_processing_data=processing_data,
                log_message="YouTube video is not yet available for status lookup",
            )
        video = items[0]
        status_data = video.get("status") or {}
        processing = video.get("processingDetails") or {}
        upload_status = status_data.get("uploadStatus")
        processing_status = processing.get("processingStatus")
        if upload_status in {"failed", "rejected", "deleted"} or processing_status in {
            "failed",
            "terminated",
        }:
            raise PublishingError("youtube_video_processing_failed")
        if processing_status == "succeeded" and upload_status in {"uploaded", "processed"}:
            return PublishingOutcome(
                status="PUBLISHED",
                external_post_id=processing_id,
                external_post_url=f"https://www.youtube.com/watch?v={processing_id}",
                provider_processing_id=processing_id,
                log_message="YouTube confirmed video processing completed",
            )
        if processing_status in {None, "processing"} or upload_status in {
            "uploaded",
            "processed",
        }:
            return PublishingOutcome(
                status="PROCESSING",
                external_post_id=processing_id,
                external_post_url=f"https://www.youtube.com/watch?v={processing_id}",
                provider_processing_id=processing_id,
                provider_processing_data=processing_data,
                log_message="YouTube is still processing the video",
            )
        raise PublishingError("youtube_processing_status_unknown", ambiguous=True)

    async def _upload_resumable(
        self,
        client: httpx.AsyncClient,
        upload_url: str,
        path: Path,
        size: int,
        mime_type: str,
    ) -> str:
        offset = 0
        while offset < size:
            chunk_length = min(UPLOAD_CHUNK_SIZE, size - offset)
            end = offset + chunk_length - 1
            try:
                response = await client.put(
                    upload_url,
                    headers={
                        "Authorization": f"Bearer {self.context.access_token}",
                        "Content-Type": mime_type,
                        "Content-Length": str(chunk_length),
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    },
                    content=file_chunks(path, start=offset, length=chunk_length),
                )
            except (httpx.TimeoutException, httpx.NetworkError):
                response = await self._check_upload_session(client, upload_url, size)
            if response.status_code in {200, 201}:
                payload = self._json_payload(response)
                video_id = payload.get("id")
                if not isinstance(video_id, str) or not video_id:
                    raise PublishingError("youtube_upload_response_invalid", ambiguous=True)
                return video_id
            if response.status_code == 308:
                next_offset = self._offset_from_range(response.headers.get("Range"))
                if next_offset <= offset:
                    raise PublishingError("youtube_upload_no_progress", retryable=True)
                offset = next_offset
                continue
            raise self._upload_error(response.status_code, response)
        raise PublishingError("youtube_upload_incomplete", ambiguous=True)

    async def _check_upload_session(
        self,
        client: httpx.AsyncClient,
        upload_url: str,
        size: int,
    ) -> httpx.Response:
        try:
            response = await client.put(
                upload_url,
                headers={
                    "Authorization": f"Bearer {self.context.access_token}",
                    "Content-Length": "0",
                    "Content-Range": f"bytes */{size}",
                },
            )
        except (httpx.TimeoutException, httpx.NetworkError):
            raise PublishingError("youtube_upload_result_ambiguous", ambiguous=True) from None
        if response.status_code not in {200, 201, 308}:
            raise self._upload_error(response.status_code, response)
        return response

    def _metadata(self) -> tuple[str, str]:
        caption = str(self.context.job.content_payload.get("caption") or "").strip()
        lines = [line.strip() for line in caption.splitlines() if line.strip()]
        default_title = str(
            self.context.job.content_payload.get("source_channel") or "Telegram video"
        )
        title = self._truncate_utf16(lines[0] if lines else default_title, 100)
        description = self._truncate_utf16(caption, 5000)
        return title, description

    def _tags(self) -> list[str]:
        caption = str(self.context.job.content_payload.get("caption") or "")
        tags: list[str] = []
        seen: set[str] = set()
        remaining_units = 500
        for token in re.findall(r"(?<![\w/])#([\w]+)", caption):
            key = token.casefold()
            token_units = len(token.encode("utf-16-le")) // 2
            if key not in seen and token_units <= remaining_units:
                tags.append(token)
                seen.add(key)
                remaining_units -= token_units
        return tags

    @staticmethod
    def _truncate_utf16(value: str, maximum: int) -> str:
        result: list[str] = []
        units = 0
        for character in value:
            width = len(character.encode("utf-16-le")) // 2
            if units + width > maximum:
                break
            result.append(character)
            units += width
        return "".join(result)

    @staticmethod
    def _trusted_upload_url(value: str) -> bool:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").casefold()
        return (
            parsed.scheme == "https"
            and parsed.username is None
            and parsed.password is None
            and host in {"www.googleapis.com", "youtube.googleapis.com"}
        )

    @staticmethod
    def _json_payload(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _offset_from_range(value: str | None) -> int:
        if not value:
            return 0
        match = re.fullmatch(r"bytes=0-(\d+)", value.strip())
        return int(match.group(1)) + 1 if match else 0

    @classmethod
    def _upload_error(cls, status_code: int, response: httpx.Response) -> PublishingError:
        payload = cls._json_payload(response)
        errors = payload.get("error")
        if status_code == 429:
            return PublishingError("youtube_quota_or_rate_limit")
        if status_code >= 500:
            return PublishingError("youtube_provider_unavailable", retryable=True)
        if isinstance(errors, dict):
            reasons = []
            for item in errors.get("errors", []):
                if isinstance(item, dict) and isinstance(item.get("reason"), str):
                    reasons.append(item["reason"])
            if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
                return PublishingError("youtube_quota_exceeded")
        if status_code in (401, 403):
            return PublishingError("youtube_permission_or_quota_denied")
        return PublishingError("youtube_upload_rejected")
