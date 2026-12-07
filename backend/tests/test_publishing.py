import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.social import SocialPlatformName
from app.services.publishing.base import _response_error
from app.services.publishing.media import _detected_mime
from app.services.publishing.facebook import FacebookPublisher
from app.services.publishing.instagram import InstagramPublisher
from app.services.publishing.tiktok import MAX_CHUNK_SIZE, TikTokPublisher
from app.services.publishing.types import (
    MediaAsset,
    PublisherContext,
    PublishingError,
)
from app.services.publishing.youtube import YouTubePublisher


def _youtube_publisher(path: Path) -> YouTubePublisher:
    job = SimpleNamespace(
        platform="YOUTUBE",
        content_payload={
            "content_type": "VIDEO",
            "caption": "Launch day #autopost #launch",
            "source_channel": "Channel",
        },
    )
    account = SimpleNamespace(
        is_active=True,
        connection_status="CONNECTED",
        encrypted_access_token="encrypted",
        platform=SocialPlatformName.YOUTUBE,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    asset = MediaAsset(
        media_id="media-1",
        object_key="video.mp4",
        media_type="VIDEO",
        mime_type="video/mp4",
        size=path.stat().st_size,
        path=path,
    )
    return YouTubePublisher(
        PublisherContext(
            job=job,
            account=account,
            access_token="test-token",
            settings=SimpleNamespace(),
            media=[asset],
            session=None,  # type: ignore[arg-type]
        )
    )


def _account(platform: SocialPlatformName, scopes: list[str], **values):
    return SimpleNamespace(
        is_active=True,
        connection_status="CONNECTED",
        encrypted_access_token="encrypted",
        platform=platform,
        scopes=scopes,
        external_account_id="account-123",
        account_type="PROFESSIONAL",
        username="creator",
        **values,
    )


def _asset(
    path: Path,
    *,
    media_type: str,
    mime_type: str,
    object_key: str,
) -> MediaAsset:
    return MediaAsset(
        media_id="media-1",
        object_key=object_key,
        media_type=media_type,
        mime_type=mime_type,
        size=path.stat().st_size,
        path=path,
    )


@pytest.mark.asyncio
async def test_youtube_resumable_upload_and_processing_confirmation(tmp_path: Path) -> None:
    video_path = tmp_path / "video.mp4"
    video_path.write_bytes(b"video-content")
    publisher = _youtube_publisher(video_path)
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            metadata = json.loads(request.content)
            observed["metadata"] = metadata
            return httpx.Response(
                200,
                headers={
                    "Location": (
                        "https://www.googleapis.com/upload/youtube/v3/videos"
                        "?upload_id=opaque"
                    )
                },
            )
        if request.method == "PUT":
            observed["content_range"] = request.headers["Content-Range"]
            observed["uploaded"] = request.content
            return httpx.Response(201, json={"id": "video-123"})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "status": {"uploadStatus": "processed"},
                        "processingDetails": {"processingStatus": "succeeded"},
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await publisher.publish_post(client)
        assert outcome.status == "PROCESSING"
        assert outcome.external_post_id == "video-123"
        completed = await publisher.get_publish_status(
            client,
            "video-123",
            {"stage": "youtube_processing"},
        )

    assert completed.status == "PUBLISHED"
    assert completed.external_post_url == "https://www.youtube.com/watch?v=video-123"
    assert observed["content_range"] == f"bytes 0-{video_path.stat().st_size - 1}/{video_path.stat().st_size}"
    assert observed["uploaded"] == b"video-content"
    metadata = observed["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["status"]["privacyStatus"] == "private"
    assert metadata["snippet"]["tags"] == ["autopost", "launch"]


@pytest.mark.asyncio
async def test_facebook_text_post_requires_provider_confirmation() -> None:
    context = PublisherContext(
        job=SimpleNamespace(
            platform="FACEBOOK",
            content_payload={"content_type": "TEXT", "caption": "Hello Page"},
        ),
        account=_account(
            SocialPlatformName.FACEBOOK,
            ["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
        ),
        access_token="page-token",
        settings=SimpleNamespace(facebook_graph_api_version="v27.0"),
        media=[],
        session=None,  # type: ignore[arg-type]
    )
    publisher = FacebookPublisher(context)
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["method"] = request.method
        observed["url"] = str(request.url)
        observed["body"] = request.content.decode()
        return httpx.Response(200, json={"id": "page_123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await publisher.publish_post(client)

    assert outcome.status == "PUBLISHED"
    assert outcome.external_post_id == "page_123"
    assert observed["method"] == "POST"
    assert "/account-123/feed" in str(observed["url"])
    assert "Hello+Page" in str(observed["body"])


@pytest.mark.asyncio
async def test_instagram_photo_container_is_published_after_processing(
    tmp_path: Path,
) -> None:
    image_path = tmp_path / "photo.jpg"
    image_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 13)
    context = PublisherContext(
        job=SimpleNamespace(
            platform="INSTAGRAM",
            content_payload={"content_type": "PHOTO", "caption": "Hello #world"},
        ),
        account=_account(
            SocialPlatformName.INSTAGRAM,
            [
                "instagram_basic",
                "instagram_content_publish",
                "pages_show_list",
                "pages_read_engagement",
            ],
        ),
        access_token="page-token",
        settings=SimpleNamespace(
            facebook_graph_api_version="v27.0",
            minio_public_endpoint="https://media.example.com",
            minio_access_key="minio-user",
            minio_secret_key="minio-password",
            minio_bucket_original="original-media",
        ),
        media=[
            _asset(
                image_path,
                media_type="PHOTO",
                mime_type="image/jpeg",
                object_key="users/1/photo.jpg",
            )
        ],
        session=None,  # type: ignore[arg-type]
    )
    publisher = InstagramPublisher(context)
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/media"):
            observed["container_form"] = request.content.decode()
            return httpx.Response(200, json={"id": "container-1"})
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": "FINISHED"})
        return httpx.Response(200, json={"id": "instagram-media-1"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await publisher.publish_post(client)

    assert outcome.status == "PUBLISHED"
    assert outcome.external_post_id == "instagram-media-1"
    assert "image_url=" in str(observed["container_form"])
    assert "media_publish" in outcome.log_message or "confirmed" in outcome.log_message


@pytest.mark.asyncio
async def test_tiktok_video_chunk_plan_avoids_subminimum_remainder() -> None:
    job = SimpleNamespace(platform="TIKTOK", content_payload={})
    account = SimpleNamespace()
    context = PublisherContext(
        job=job,
        account=account,
        access_token="test-token",
        settings=SimpleNamespace(),
        media=[],
        session=None,  # type: ignore[arg-type]
    )
    publisher = TikTokPublisher(context)
    video_size = MAX_CHUNK_SIZE + 1
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "data": {
                    "publish_id": "publish-123",
                    "upload_url": "https://upload.tiktokapis.com/upload",
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        publish_id, _ = await publisher._initialize_video(
            client,
            video_size,
            "A video",
            "PUBLIC_TO_EVERYONE",
            {},
        )

    source_info = captured["source_info"]
    assert isinstance(source_info, dict)
    assert publish_id == "publish-123"
    assert source_info["total_chunk_count"] == 2
    assert source_info["chunk_size"] == video_size // 2


@pytest.mark.asyncio
async def test_tiktok_photo_post_uses_creator_privacy_and_pull_source(
    tmp_path: Path,
) -> None:
    image_path = tmp_path / "photo.jpg"
    image_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 13)
    context = PublisherContext(
        job=SimpleNamespace(
            platform="TIKTOK",
            content_payload={
                "content_type": "PHOTO",
                "caption": "Hello",
                "tiktok_options": {
                    "user_consented": True,
                    "privacy_level": "SELF_ONLY",
                },
            },
        ),
        account=_account(
            SocialPlatformName.TIKTOK,
            ["user.info.basic", "video.publish"],
        ),
        access_token="creator-token",
        settings=SimpleNamespace(
            minio_public_endpoint="https://media.example.com",
            minio_access_key="minio-user",
            minio_secret_key="minio-password",
            minio_bucket_original="original-media",
        ),
        media=[
            _asset(
                image_path,
                media_type="PHOTO",
                mime_type="image/jpeg",
                object_key="users/1/photo.jpg",
            )
        ],
        session=None,  # type: ignore[arg-type]
    )
    publisher = TikTokPublisher(context)
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/creator_info/query/"):
            return httpx.Response(
                200,
                json={"data": {"privacy_level_options": ["SELF_ONLY"]}},
            )
        observed.update(json.loads(request.content))
        return httpx.Response(200, json={"data": {"publish_id": "photo-post-1"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await publisher.publish_post(client)

    assert outcome.status == "PROCESSING"
    assert outcome.provider_processing_id == "photo-post-1"
    post_info = observed["post_info"]
    source_info = observed["source_info"]
    assert isinstance(post_info, dict) and post_info["privacy_level"] == "SELF_ONLY"
    assert isinstance(source_info, dict) and source_info["source"] == "PULL_FROM_URL"


def test_media_signature_must_match_declared_mime(tmp_path: Path) -> None:
    image_path = tmp_path / "photo.jpg"
    image_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 13)

    assert _detected_mime(image_path, "image/jpeg") == "image/jpeg"
    with pytest.raises(PublishingError, match="media_content_type_mismatch"):
        _detected_mime(image_path, "image/png")


def test_tiktok_caption_limit_counts_utf16_code_units() -> None:
    assert TikTokPublisher._truncate_utf16("😀" * 90, 90) == "😀" * 45


def test_youtube_quota_error_is_classified_as_non_retryable() -> None:
    error = _response_error(
        403,
        {"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}]}},
        ambiguous_on_timeout=False,
    )

    assert error.code == "provider_quota_exceeded"
    assert not error.retryable


def test_publishing_api_requires_authentication() -> None:
    response = TestClient(app).get("/api/v1/publishing/jobs")

    assert response.status_code == 401
