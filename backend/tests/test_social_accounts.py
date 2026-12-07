import base64
import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError

from app.core.encryption import decrypt_social_secret, encrypt_social_secret
from app.models.social import SocialPlatformName
from app.schemas.social import SocialAccountConnect, SocialAccountResponse
import app.services.social.service as social_service
from app.services.social.service import SocialAccountService, SocialOAuthError


class FakeSession:
    def __init__(self) -> None:
        self.added = []

    def add(self, item) -> None:
        self.added.append(item)

    async def commit(self) -> None:
        return None

    async def scalar(self, statement):
        return None


class OAuthStateSession(FakeSession):
    def __init__(self) -> None:
        super().__init__()
        self.claimed = False
        self.rows = []

    async def execute(self, statement):
        if self.claimed:
            return SimpleNamespace(scalar_one_or_none=lambda: None)
        self.claimed = True
        state = SimpleNamespace(id=uuid4(), redirect_uri="https://app.example/callback")
        return SimpleNamespace(scalar_one_or_none=lambda: state)

    async def rollback(self) -> None:
        return None

    def add_all(self, rows) -> None:
        self.rows.extend(rows)


def mock_provider_http(monkeypatch, handler) -> None:
    client_type = httpx.AsyncClient

    def create_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return client_type(*args, **kwargs)

    monkeypatch.setattr(social_service.httpx, "AsyncClient", create_client)


def test_social_token_round_trip_and_rejects_tampering() -> None:
    encrypted = encrypt_social_secret("provider-access-token")
    assert encrypted != "provider-access-token"
    assert decrypt_social_secret(encrypted) == "provider-access-token"
    with pytest.raises(ValueError, match="cannot be decrypted"):
        decrypt_social_secret(encrypted[:-3] + "bad")


def test_connect_schema_rejects_frontend_redirect_uri() -> None:
    with pytest.raises(ValidationError):
        SocialAccountConnect(
            platform="FACEBOOK",
            redirect_uri="https://attacker.example/callback",
        )


def test_authorization_requests_platform_publishing_permissions() -> None:
    assert "pages_manage_posts" in SocialAccountService._scopes(SocialPlatformName.FACEBOOK)
    assert "instagram_content_publish" in SocialAccountService._scopes(
        SocialPlatformName.INSTAGRAM
    )
    assert "video.publish" in SocialAccountService._scopes(SocialPlatformName.TIKTOK)
    assert "https://www.googleapis.com/auth/youtube.upload" in SocialAccountService._scopes(
        SocialPlatformName.YOUTUBE
    )


def test_pkce_uses_s256_challenge() -> None:
    verifier, challenge = SocialAccountService._pkce_pair()
    expected = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    assert challenge == expected


def test_redirect_uri_is_fixed_from_server_configuration() -> None:
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        oauth_public_base_url="https://app.example",
        app_env="production",
    )
    assert service._callback_uri(SocialPlatformName.YOUTUBE) == (
        "https://app.example/api/v1/social-accounts/youtube/callback"
    )
    service.settings.oauth_public_base_url = "https://attacker.example/callback?next=https://example.org"
    with pytest.raises(SocialOAuthError, match="oauth_public_base_url_invalid"):
        service._callback_uri(SocialPlatformName.FACEBOOK)


def test_development_callback_uses_loopback_when_public_url_is_unset() -> None:
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(oauth_public_base_url="", app_env="development")
    assert service._callback_uri(SocialPlatformName.FACEBOOK) == (
        "http://localhost/api/v1/social-accounts/facebook/callback"
    )


@pytest.mark.asyncio
async def test_google_authorization_requests_channel_and_upload_scopes_with_pkce() -> None:
    session = FakeSession()
    service = SocialAccountService(session)  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        oauth_public_base_url="https://app.example",
        app_env="production",
        oauth_state_ttl_seconds=600,
        youtube_client_id="google-client-id",
    )
    authorization_url = await service.start_connect(
        uuid4(),
        SocialPlatformName.YOUTUBE,
    )
    query = parse_qs(urlsplit(authorization_url).query)
    verifier = decrypt_social_secret(session.added[0].encrypted_code_verifier)
    expected = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    assert query["code_challenge"] == [expected]
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == [" ".join(service._scopes(SocialPlatformName.YOUTUBE))]
    assert query["prompt"] == ["consent"]
    assert session.added[0].redirect_uri == query["redirect_uri"][0]


@pytest.mark.asyncio
async def test_meta_page_discovery_uses_granted_publishing_scopes(monkeypatch) -> None:
    def handler(request):
        query = parse_qs(request.url.query)
        if request.url.path.endswith("/oauth/access_token") and query.get("code"):
            return httpx.Response(200, json={"access_token": "short-user-token"})
        if request.url.path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "long-user-token", "expires_in": 3600})
        if request.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={
                "data": {
                    "is_valid": True,
                    "scopes": [
                        "pages_show_list",
                        "pages_read_engagement",
                        "pages_manage_posts",
                    ],
                }
            })
        if request.url.path.endswith("/me/accounts"):
            return httpx.Response(200, json={"data": [{
                "id": "page-1",
                "name": "Page One",
                "access_token": "page-token",
                "tasks": ["ANALYZE"],
            }]})
        return httpx.Response(404)

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        facebook_app_id="meta-id",
        facebook_app_secret="meta-secret",
        instagram_app_id="",
        instagram_app_secret="",
        facebook_graph_api_version="v27.0",
    )
    oauth_state = SimpleNamespace(redirect_uri="https://app.example/callback")
    async with social_service.httpx.AsyncClient(timeout=20) as client:
        candidates = await service._meta_candidates(
            client,
            SocialPlatformName.FACEBOOK,
            "authorization-code",
            oauth_state,
        )
    assert len(candidates) == 1
    assert candidates[0]["external_account_id"] == "page-1"
    assert decrypt_social_secret(candidates[0]["encrypted_access_token"]) == "page-token"
    assert decrypt_social_secret(candidates[0]["encrypted_refresh_token"]) == "long-user-token"
    assert candidates[0]["scopes"] == [
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_posts",
    ]
    assert candidates[0]["token_expires_at"] is None
    assert candidates[0]["refresh_token_expires_at"] is not None


@pytest.mark.asyncio
async def test_instagram_discovery_only_returns_linked_professional_accounts(monkeypatch) -> None:
    def handler(request):
        query = parse_qs(request.url.query)
        if request.url.path.endswith("/oauth/access_token") and query.get("code"):
            return httpx.Response(200, json={"access_token": "short-user-token"})
        if request.url.path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "long-user-token", "expires_in": 3600})
        if request.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {
                "is_valid": True,
                "scopes": [
                    "instagram_basic",
                    "pages_show_list",
                    "pages_read_engagement",
                    "instagram_content_publish",
                ],
            }})
        return httpx.Response(200, json={"data": [
            {"id": "page-without-instagram", "name": "Page"},
            {
                "id": "page-with-instagram",
                "name": "Business Page",
                "access_token": "page-token",
                "instagram_business_account": {
                    "id": "professional-account",
                    "username": "creator",
                    "name": "Creator Account",
                },
            },
        ]})

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        facebook_app_id="meta-id",
        facebook_app_secret="meta-secret",
        instagram_app_id="",
        instagram_app_secret="",
        facebook_graph_api_version="v27.0",
    )
    async with social_service.httpx.AsyncClient(timeout=20) as client:
        candidates = await service._meta_candidates(
            client,
            SocialPlatformName.INSTAGRAM,
            "authorization-code",
            SimpleNamespace(redirect_uri="https://app.example/callback"),
        )
    assert len(candidates) == 1
    assert candidates[0]["external_account_id"] == "professional-account"
    assert candidates[0]["account_type"] == "PROFESSIONAL"
    assert candidates[0]["metadata_json"]["facebook_page_id"] == "page-with-instagram"


@pytest.mark.asyncio
async def test_tiktok_authorization_discovers_user_with_publish_scope(monkeypatch) -> None:
    def handler(request):
        if request.url.path.endswith("/oauth/token/"):
            return httpx.Response(200, json={
                "access_token": "tiktok-access",
                "refresh_token": "tiktok-refresh",
                "open_id": "tt-user-1",
                "scope": "user.info.basic,video.publish",
                "expires_in": 3600,
            })
        return httpx.Response(200, json={
            "data": {"user": {"open_id": "tt-user-1", "display_name": "Creator"}}
        })

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        tiktok_client_key="client-key",
        tiktok_client_secret="client-secret",
    )
    async with social_service.httpx.AsyncClient(timeout=20) as client:
        candidates = await service._tiktok_candidates(
            client,
            "authorization-code",
            SimpleNamespace(redirect_uri="https://app.example/callback"),
        )
    assert candidates[0]["external_account_id"] == "tt-user-1"
    assert candidates[0]["account_name"] == "Creator"
    assert candidates[0]["scopes"] == ["user.info.basic", "video.publish"]


@pytest.mark.asyncio
async def test_youtube_discovery_sends_pkce_verifier_and_handles_channels(monkeypatch) -> None:
    observed_verifier = []

    def handler(request):
        if request.url.path == "/token":
            observed_verifier.append(parse_qs(request.content.decode())["code_verifier"][0])
            return httpx.Response(200, json={
                "access_token": "youtube-access",
                "refresh_token": "youtube-refresh",
                "scope": (
                    "https://www.googleapis.com/auth/youtube.readonly "
                    "https://www.googleapis.com/auth/youtube.upload"
                ),
                "expires_in": 3600,
            })
        return httpx.Response(200, json={"items": [{
            "id": "channel-1",
            "snippet": {
                "title": "Channel One",
                "customUrl": "@channel",
                "thumbnails": {"default": {"url": "https://img.example/channel.jpg"}},
            },
        }]})

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        youtube_client_id="google-id",
        youtube_client_secret="google-secret",
    )
    verifier = "stored-code-verifier"
    async with social_service.httpx.AsyncClient(timeout=20) as client:
        candidates = await service._youtube_candidates(
            client,
            "authorization-code",
            SimpleNamespace(
                redirect_uri="https://app.example/callback",
                encrypted_code_verifier=encrypt_social_secret(verifier),
            ),
        )
    assert observed_verifier == [verifier]
    assert candidates[0]["external_account_id"] == "channel-1"
    assert candidates[0]["profile_image_url"] == "https://img.example/channel.jpg"


@pytest.mark.asyncio
async def test_tiktok_refresh_rotates_the_refresh_token(monkeypatch) -> None:
    def handler(request):
        body = parse_qs(request.content.decode())
        assert body["grant_type"] == ["refresh_token"]
        assert body["refresh_token"] == ["old-refresh"]
        return httpx.Response(200, json={
            "access_token": "new-access",
            "refresh_token": "rotated-refresh",
            "expires_in": 7200,
            "refresh_expires_in": 180 * 24 * 60 * 60,
        })

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        tiktok_client_key="client-key",
        tiktok_client_secret="client-secret",
    )
    account = SimpleNamespace(
        platform=SocialPlatformName.TIKTOK,
        encrypted_access_token=encrypt_social_secret("old-access"),
        encrypted_refresh_token=encrypt_social_secret("old-refresh"),
        token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        refresh_token_expires_at=None,
        last_refreshed_at=None,
    )
    await service._refresh_if_needed(account)
    assert decrypt_social_secret(account.encrypted_access_token) == "new-access"
    assert decrypt_social_secret(account.encrypted_refresh_token) == "rotated-refresh"
    assert account.refresh_token_expires_at is not None


@pytest.mark.asyncio
async def test_google_refresh_preserves_existing_token_if_provider_omits_one(monkeypatch) -> None:
    def handler(request):
        body = parse_qs(request.content.decode())
        assert body["grant_type"] == ["refresh_token"]
        return httpx.Response(200, json={"access_token": "new-google-access", "expires_in": 3600})

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        youtube_client_id="google-id",
        youtube_client_secret="google-secret",
    )
    account = SimpleNamespace(
        platform=SocialPlatformName.YOUTUBE,
        encrypted_access_token=encrypt_social_secret("old-google-access"),
        encrypted_refresh_token=encrypt_social_secret("keep-this-refresh"),
        token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        refresh_token_expires_at=None,
        last_refreshed_at=None,
    )
    await service._refresh_if_needed(account)
    assert decrypt_social_secret(account.encrypted_access_token) == "new-google-access"
    assert decrypt_social_secret(account.encrypted_refresh_token) == "keep-this-refresh"


@pytest.mark.asyncio
async def test_meta_page_refresh_keeps_page_token_lifetime_separate(monkeypatch) -> None:
    def handler(request):
        if request.url.path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "renewed-user-token", "expires_in": 5183944})
        return httpx.Response(200, json={"data": [{
            "id": "page-1",
            "access_token": "renewed-page-token",
        }]})

    mock_provider_http(monkeypatch, handler)
    service = SocialAccountService(FakeSession())  # type: ignore[arg-type]
    service.settings = SimpleNamespace(
        facebook_app_id="meta-id",
        facebook_app_secret="meta-secret",
        instagram_app_id="",
        instagram_app_secret="",
        facebook_graph_api_version="v27.0",
    )
    account = SimpleNamespace(
        platform=SocialPlatformName.FACEBOOK,
        external_account_id="page-1",
        encrypted_access_token=encrypt_social_secret("old-page-token"),
        encrypted_refresh_token=encrypt_social_secret("old-user-token"),
        token_expires_at=None,
        refresh_token_expires_at=None,
    )
    async with social_service.httpx.AsyncClient(timeout=15) as client:
        await service._refresh_meta_account(client, account, "old-user-token")
    assert decrypt_social_secret(account.encrypted_access_token) == "renewed-page-token"
    assert decrypt_social_secret(account.encrypted_refresh_token) == "renewed-user-token"
    assert account.token_expires_at is None
    assert account.refresh_token_expires_at is not None


@pytest.mark.asyncio
async def test_oauth_state_cannot_be_consumed_twice() -> None:
    session = OAuthStateSession()
    service = SocialAccountService(session)  # type: ignore[arg-type]
    service._exchange_and_discover = AsyncMock(return_value=[{
        "external_account_id": "page-1",
        "account_name": "Page One",
        "username": None,
        "encrypted_access_token": encrypt_social_secret("page-token"),
        "encrypted_refresh_token": None,
        "token_type": None,
        "scopes": [],
        "token_expires_at": None,
        "refresh_token_expires_at": None,
        "account_type": "PAGE",
        "profile_image_url": None,
        "metadata_json": {},
    }])

    transaction = await service.handle_callback(
        SocialPlatformName.FACEBOOK,
        "single-use-state",
        "one-time-code",
        None,
    )
    assert transaction
    assert len(session.rows) == 1
    with pytest.raises(SocialOAuthError, match="invalid_or_expired_state"):
        await service.handle_callback(
            SocialPlatformName.FACEBOOK,
            "single-use-state",
            "one-time-code",
            None,
        )
    assert service._exchange_and_discover.await_count == 1


def test_account_response_schema_excludes_token_fields() -> None:
    fields = SocialAccountResponse.model_fields
    assert "encrypted_access_token" not in fields
    assert "encrypted_refresh_token" not in fields
    assert "token_type" not in fields
