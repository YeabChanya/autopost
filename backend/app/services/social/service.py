import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.encryption import decrypt_social_secret, encrypt_social_secret
from app.models.social import (
    SocialAccount,
    SocialOAuthCandidate,
    SocialOAuthState,
    SocialPlatformName,
)


class SocialOAuthError(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class SocialAccountService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = get_settings()

    def _base_url(self) -> str:
        value = self.settings.oauth_public_base_url.strip()
        if not value and self.settings.app_env.lower() != "production":
            value = "http://localhost"
        value = value.rstrip("/")
        parsed = urlsplit(value)
        local_http = (
            self.settings.app_env.lower() != "production"
            and parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1"}
        )
        if (
            not parsed.netloc
            or parsed.scheme != "https" and not local_http
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise SocialOAuthError("oauth_public_base_url_invalid")
        return value

    def _callback_uri(self, platform: SocialPlatformName) -> str:
        return f"{self._base_url()}/api/v1/social-accounts/{platform.value.lower()}/callback"

    @staticmethod
    def _scopes(platform: SocialPlatformName) -> list[str]:
        if platform == SocialPlatformName.FACEBOOK:
            return ["pages_show_list", "pages_read_engagement", "pages_manage_posts"]
        if platform == SocialPlatformName.INSTAGRAM:
            return [
                "instagram_basic",
                "pages_show_list",
                "pages_read_engagement",
                "instagram_content_publish",
            ]
        if platform == SocialPlatformName.TIKTOK:
            return ["user.info.basic", "video.publish"]
        if platform == SocialPlatformName.YOUTUBE:
            return [
                "https://www.googleapis.com/auth/youtube.readonly",
                "https://www.googleapis.com/auth/youtube.upload",
            ]
        raise SocialOAuthError("unsupported_provider")

    @staticmethod
    def _pkce_pair() -> tuple[str, str]:
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        return verifier, challenge

    async def start_connect(
        self,
        user_id: UUID,
        platform: SocialPlatformName,
        reconnect_account_id: UUID | None = None,
    ) -> str:
        if reconnect_account_id:
            existing = await self.get_account(user_id, reconnect_account_id)
            if existing is None or existing.platform != platform:
                raise SocialOAuthError("account_not_found")
        redirect_uri = self._callback_uri(platform)
        state = secrets.token_urlsafe(32)
        verifier: str | None = None
        challenge: str | None = None
        if platform == SocialPlatformName.YOUTUBE:
            verifier, challenge = self._pkce_pair()

        oauth_state = SocialOAuthState(
            user_id=user_id,
            platform=platform,
            state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
            redirect_uri=redirect_uri,
            reconnect_account_id=reconnect_account_id,
            encrypted_code_verifier=encrypt_social_secret(verifier) if verifier else None,
            expires_at=datetime.now(timezone.utc)
            + timedelta(seconds=self.settings.oauth_state_ttl_seconds),
        )
        params: dict[str, str]
        if platform in (SocialPlatformName.FACEBOOK, SocialPlatformName.INSTAGRAM):
            app_id = self.settings.instagram_app_id if platform == SocialPlatformName.INSTAGRAM else ""
            app_id = app_id or self.settings.facebook_app_id
            if not app_id:
                raise SocialOAuthError("provider_not_configured")
            params = {
                "client_id": app_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "scope": ",".join(self._scopes(platform)),
                "response_type": "code",
            }
            authorization_url = (
                f"https://www.facebook.com/{self.settings.facebook_graph_api_version}"
                f"/dialog/oauth?{urlencode(params)}"
            )
        elif platform == SocialPlatformName.TIKTOK:
            if not self.settings.tiktok_client_key:
                raise SocialOAuthError("provider_not_configured")
            params = {
                "client_key": self.settings.tiktok_client_key,
                "scope": ",".join(self._scopes(platform)),
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "state": state,
            }
            authorization_url = f"https://www.tiktok.com/v2/auth/authorize/?{urlencode(params)}"
        elif platform == SocialPlatformName.YOUTUBE:
            if not self.settings.youtube_client_id:
                raise SocialOAuthError("provider_not_configured")
            params = {
                "client_id": self.settings.youtube_client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(self._scopes(platform)),
                "state": state,
                "access_type": "offline",
                "include_granted_scopes": "true",
                "code_challenge": challenge or "",
                "code_challenge_method": "S256",
            }
            params["prompt"] = "consent"
            authorization_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
        else:
            raise SocialOAuthError("unsupported_provider")

        self.session.add(oauth_state)
        await self.session.commit()
        return authorization_url

    async def handle_callback(
        self,
        platform: SocialPlatformName,
        state: str,
        code: str | None,
        provider_error: str | None,
    ) -> UUID:
        if not state or len(state) > 512:
            raise SocialOAuthError("invalid_state")
        now = datetime.now(timezone.utc)
        state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
        result = await self.session.execute(
            update(SocialOAuthState)
            .where(
                SocialOAuthState.platform == platform,
                SocialOAuthState.state_hash == state_hash,
                SocialOAuthState.used_at.is_(None),
                SocialOAuthState.expires_at > now,
            )
            .values(used_at=now)
            .returning(SocialOAuthState)
        )
        oauth_state = result.scalar_one_or_none()
        if oauth_state is None:
            await self.session.rollback()
            raise SocialOAuthError("invalid_or_expired_state")
        await self.session.commit()

        if provider_error:
            raise SocialOAuthError("authorization_denied")
        if not code or len(code) > 4000:
            raise SocialOAuthError("authorization_code_missing")

        try:
            candidates = await self._exchange_and_discover(platform, code, oauth_state)
        except SocialOAuthError:
            raise
        except (httpx.TimeoutException, httpx.NetworkError):
            raise SocialOAuthError("provider_unavailable") from None
        except (KeyError, TypeError, ValueError):
            raise SocialOAuthError("provider_response_invalid") from None

        if not candidates:
            raise SocialOAuthError("no_eligible_accounts")
        self.session.add_all(
            SocialOAuthCandidate(oauth_state_id=oauth_state.id, **candidate)
            for candidate in candidates
        )
        await self.session.commit()
        return oauth_state.id

    async def _exchange_and_discover(
        self,
        platform: SocialPlatformName,
        code: str,
        oauth_state: SocialOAuthState,
    ) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as client:
            if platform in (SocialPlatformName.FACEBOOK, SocialPlatformName.INSTAGRAM):
                return await self._meta_candidates(client, platform, code, oauth_state)
            if platform == SocialPlatformName.TIKTOK:
                return await self._tiktok_candidates(client, code, oauth_state)
            return await self._youtube_candidates(client, code, oauth_state)

    async def _checked_json(self, response: httpx.Response) -> dict[str, Any]:
        if response.is_error:
            if response.status_code in (401, 403):
                raise SocialOAuthError("provider_unauthorized")
            raise SocialOAuthError("provider_request_failed")
        payload = response.json()
        if not isinstance(payload, dict):
            raise SocialOAuthError("provider_response_invalid")
        return payload

    async def _meta_candidates(
        self,
        client: httpx.AsyncClient,
        platform: SocialPlatformName,
        code: str,
        oauth_state: SocialOAuthState,
    ) -> list[dict[str, Any]]:
        app_id = self.settings.instagram_app_id if platform == SocialPlatformName.INSTAGRAM else ""
        app_secret = self.settings.instagram_app_secret if platform == SocialPlatformName.INSTAGRAM else ""
        app_id = app_id or self.settings.facebook_app_id
        app_secret = app_secret or self.settings.facebook_app_secret
        if not app_id or not app_secret:
            raise SocialOAuthError("provider_not_configured")

        graph = f"https://graph.facebook.com/{self.settings.facebook_graph_api_version}"
        token_data = await self._checked_json(await client.get(
            f"{graph}/oauth/access_token",
            params={
                "client_id": app_id,
                "client_secret": app_secret,
                "redirect_uri": oauth_state.redirect_uri,
                "code": code,
            },
        ))
        short_token = token_data.get("access_token")
        if not short_token:
            raise SocialOAuthError("provider_response_invalid")
        long_data = await self._checked_json(await client.get(
            f"{graph}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": short_token,
            },
        ))
        user_token = long_data.get("access_token")
        if not user_token:
            raise SocialOAuthError("provider_response_invalid")
        expires_in = long_data.get("expires_in")
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
            if expires_in
            else None
        )
        fields = "id,name,access_token,tasks"
        if platform == SocialPlatformName.INSTAGRAM:
            fields += ",instagram_business_account{id,username,name,profile_picture_url}"
        debug_response = await self._checked_json(await client.get(
            f"{graph}/debug_token",
            params={
                "input_token": user_token,
                "access_token": f"{app_id}|{app_secret}",
            },
        ))
        debug_data = debug_response.get("data", {})
        if not isinstance(debug_data, dict):
            raise SocialOAuthError("provider_response_invalid")
        if not debug_data.get("is_valid", False):
            raise SocialOAuthError("provider_unauthorized")
        granted_scopes = debug_data.get("scopes", [])
        if not isinstance(granted_scopes, list):
            raise SocialOAuthError("provider_response_invalid")
        if not set(self._scopes(platform)).issubset(set(granted_scopes)):
            raise SocialOAuthError("insufficient_scopes")
        pages: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _ in range(100):
            params: dict[str, Any] = {
                "access_token": user_token,
                "fields": fields,
                "limit": 100,
            }
            if cursor:
                params["after"] = cursor
            page_data = await self._checked_json(await client.get(
                f"{graph}/me/accounts",
                params=params,
            ))
            page_items = page_data.get("data", [])
            if not isinstance(page_items, list):
                raise SocialOAuthError("provider_response_invalid")
            pages.extend(page for page in page_items if isinstance(page, dict))
            paging = page_data.get("paging") or {}
            cursors = paging.get("cursors") or {} if isinstance(paging, dict) else {}
            next_cursor = cursors.get("after") if isinstance(cursors, dict) else None
            if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        else:
            raise SocialOAuthError("provider_response_invalid")

        candidates: list[dict[str, Any]] = []
        for page in pages:
            if not page.get("id") or not page.get("access_token"):
                continue
            if platform == SocialPlatformName.FACEBOOK:
                candidates.append(self._candidate(
                    external_id=str(page["id"]),
                    name=str(page.get("name") or page["id"]),
                    access_token=page["access_token"],
                    refresh_token=user_token,
                    expires_at=None,
                    refresh_expires_at=expires_at,
                    scopes=granted_scopes,
                    account_type="PAGE",
                    metadata={"tasks": page.get("tasks", [])},
                ))
                continue

            instagram = page.get("instagram_business_account")
            if not isinstance(instagram, dict) or not instagram.get("id"):
                continue
            candidates.append(self._candidate(
                external_id=str(instagram["id"]),
                name=str(instagram.get("name") or instagram.get("username") or instagram["id"]),
                username=instagram.get("username"),
                access_token=page["access_token"],
                refresh_token=user_token,
                expires_at=None,
                refresh_expires_at=expires_at,
                scopes=granted_scopes,
                account_type="PROFESSIONAL",
                image=instagram.get("profile_picture_url"),
                metadata={"facebook_page_id": str(page["id"])},
            ))
        return candidates

    async def _tiktok_candidates(
        self,
        client: httpx.AsyncClient,
        code: str,
        oauth_state: SocialOAuthState,
    ) -> list[dict[str, Any]]:
        if not self.settings.tiktok_client_key or not self.settings.tiktok_client_secret:
            raise SocialOAuthError("provider_not_configured")
        token = await self._checked_json(await client.post(
            "https://open.tiktokapis.com/v2/oauth/token/",
            data={
                "client_key": self.settings.tiktok_client_key,
                "client_secret": self.settings.tiktok_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": oauth_state.redirect_uri,
            },
        ))
        access_token = token.get("access_token")
        if not access_token:
            raise SocialOAuthError("provider_response_invalid")
        profile_response = await client.get(
            "https://open.tiktokapis.com/v2/user/info/",
            params={"fields": "open_id,display_name,avatar_url"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        profile_data = await self._checked_json(profile_response)
        profile_error = profile_data.get("error") or {}
        if not isinstance(profile_error, dict):
            raise SocialOAuthError("provider_response_invalid")
        if profile_error.get("code") not in (None, "ok"):
            raise SocialOAuthError("provider_request_failed")
        profile_container = profile_data.get("data") or {}
        user = profile_container.get("user") or {} if isinstance(profile_container, dict) else {}
        if not isinstance(user, dict):
            raise SocialOAuthError("provider_response_invalid")
        external_id = user.get("open_id") or token.get("open_id")
        if not external_id:
            raise SocialOAuthError("provider_response_invalid")
        expires_at = self._expires_at(token.get("expires_in"))
        refresh_expires_at = self._expires_at(token.get("refresh_expires_in"))
        granted_scopes = self._split_scopes(token.get("scope"))
        if not set(self._scopes(SocialPlatformName.TIKTOK)).issubset(set(granted_scopes)):
            raise SocialOAuthError("insufficient_scopes")
        return [self._candidate(
            external_id=str(external_id),
            name=str(user.get("display_name") or external_id),
            access_token=access_token,
            refresh_token=token.get("refresh_token"),
            expires_at=expires_at,
            refresh_expires_at=refresh_expires_at,
            scopes=granted_scopes,
            account_type="USER",
            image=user.get("avatar_url"),
            token_type=token.get("token_type"),
        )]

    async def _youtube_candidates(
        self,
        client: httpx.AsyncClient,
        code: str,
        oauth_state: SocialOAuthState,
    ) -> list[dict[str, Any]]:
        if not self.settings.youtube_client_id or not self.settings.youtube_client_secret:
            raise SocialOAuthError("provider_not_configured")
        verifier = (
            decrypt_social_secret(oauth_state.encrypted_code_verifier)
            if oauth_state.encrypted_code_verifier
            else None
        )
        form = {
            "code": code,
            "client_id": self.settings.youtube_client_id,
            "client_secret": self.settings.youtube_client_secret,
            "redirect_uri": oauth_state.redirect_uri,
            "grant_type": "authorization_code",
        }
        if verifier:
            form["code_verifier"] = verifier
        token = await self._checked_json(await client.post(
            "https://oauth2.googleapis.com/token",
            data=form,
        ))
        access_token = token.get("access_token")
        if not access_token:
            raise SocialOAuthError("provider_response_invalid")
        granted_scopes = self._split_scopes(token.get("scope"))
        if not set(self._scopes(SocialPlatformName.YOUTUBE)).issubset(set(granted_scopes)):
            raise SocialOAuthError("insufficient_scopes")
        channels: list[dict[str, Any]] = []
        page_token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(20):
            params: dict[str, Any] = {"part": "snippet", "mine": "true", "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            channel_data = await self._checked_json(await client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params=params,
                headers={"Authorization": f"Bearer {access_token}"},
            ))
            items = channel_data.get("items", [])
            if not isinstance(items, list):
                raise SocialOAuthError("provider_response_invalid")
            channels.extend(item for item in items if isinstance(item, dict))
            next_page_token = channel_data.get("nextPageToken")
            if not isinstance(next_page_token, str) or next_page_token in seen_tokens:
                break
            seen_tokens.add(next_page_token)
            page_token = next_page_token
        else:
            raise SocialOAuthError("provider_response_invalid")
        candidates: list[dict[str, Any]] = []
        for channel in channels:
            snippet = channel.get("snippet") or {}
            if not isinstance(snippet, dict):
                raise SocialOAuthError("provider_response_invalid")
            thumbnail = snippet.get("thumbnails", {}).get("default", {}).get("url")
            if channel.get("id"):
                candidates.append(self._candidate(
                    external_id=str(channel["id"]),
                    name=str(snippet.get("title") or channel["id"]),
                    username=snippet.get("customUrl"),
                    access_token=access_token,
                    refresh_token=token.get("refresh_token"),
                    expires_at=self._expires_at(token.get("expires_in")),
                    refresh_expires_at=None,
                    scopes=granted_scopes,
                    account_type="CHANNEL",
                    image=thumbnail,
                    metadata={},
                    token_type=token.get("token_type"),
                ))
        return candidates

    @staticmethod
    def _split_scopes(scopes: Any) -> list[str]:
        if not isinstance(scopes, str):
            return []
        return [scope for scope in scopes.replace(",", " ").split() if scope]

    @staticmethod
    def _expires_at(seconds: Any) -> datetime | None:
        if seconds is None:
            return None
        return datetime.now(timezone.utc) + timedelta(seconds=int(seconds))

    @staticmethod
    def _candidate(
        *,
        external_id: str,
        name: str,
        access_token: str,
        refresh_token: str | None,
        expires_at: datetime | None,
        refresh_expires_at: datetime | None = None,
        scopes: list[str],
        account_type: str,
        username: str | None = None,
        image: str | None = None,
        metadata: dict[str, Any] | None = None,
        token_type: str | None = None,
    ) -> dict[str, Any]:
        return {
            "external_account_id": external_id,
            "account_name": name[:300],
            "username": username[:300] if username else None,
            "encrypted_access_token": encrypt_social_secret(access_token),
            "encrypted_refresh_token": encrypt_social_secret(refresh_token) if refresh_token else None,
            "token_type": token_type,
            "scopes": scopes,
            "token_expires_at": expires_at,
            "refresh_token_expires_at": refresh_expires_at,
            "account_type": account_type,
            "profile_image_url": image[:2000] if image else None,
            "metadata_json": metadata or {},
        }

    async def list_accounts(self, user_id: UUID) -> list[SocialAccount]:
        result = await self.session.execute(
            select(SocialAccount)
            .where(SocialAccount.user_id == user_id)
            .order_by(SocialAccount.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_account(self, user_id: UUID, account_id: UUID) -> SocialAccount | None:
        return await self.session.scalar(
            select(SocialAccount).where(
                SocialAccount.id == account_id,
                SocialAccount.user_id == user_id,
            )
        )

    async def list_candidates(
        self,
        user_id: UUID,
        transaction_id: UUID,
    ) -> tuple[SocialPlatformName, list[SocialOAuthCandidate]]:
        oauth_state = await self.session.scalar(
            select(SocialOAuthState).where(
                SocialOAuthState.id == transaction_id,
                SocialOAuthState.user_id == user_id,
                SocialOAuthState.used_at.is_not(None),
                SocialOAuthState.expires_at > datetime.now(timezone.utc),
            )
        )
        if oauth_state is None:
            raise SocialOAuthError("oauth_transaction_expired")
        result = await self.session.execute(
            select(SocialOAuthCandidate)
            .where(SocialOAuthCandidate.oauth_state_id == oauth_state.id)
            .order_by(SocialOAuthCandidate.account_name)
        )
        candidates = list(result.scalars().all())
        if oauth_state.reconnect_account_id:
            account = await self.get_account(user_id, oauth_state.reconnect_account_id)
            if account is None:
                raise SocialOAuthError("account_not_found")
            candidates = [
                candidate for candidate in candidates
                if candidate.external_account_id == account.external_account_id
            ]
            if not candidates:
                raise SocialOAuthError("reauthorize_identity_mismatch")
        return oauth_state.platform, candidates

    async def select_candidate(
        self,
        user_id: UUID,
        transaction_id: UUID,
        candidate_id: UUID,
    ) -> SocialAccount:
        now = datetime.now(timezone.utc)
        oauth_state = await self.session.scalar(
            select(SocialOAuthState)
            .where(
                SocialOAuthState.id == transaction_id,
                SocialOAuthState.user_id == user_id,
                SocialOAuthState.used_at.is_not(None),
                SocialOAuthState.expires_at > now,
            )
            .with_for_update()
        )
        if oauth_state is None:
            raise SocialOAuthError("oauth_transaction_expired")
        candidate = await self.session.scalar(
            select(SocialOAuthCandidate)
            .where(
                SocialOAuthCandidate.id == candidate_id,
                SocialOAuthCandidate.oauth_state_id == oauth_state.id,
            )
            .with_for_update()
        )
        if candidate is None:
            raise SocialOAuthError("oauth_candidate_not_found")
        if oauth_state.reconnect_account_id:
            account = await self.session.scalar(
                select(SocialAccount)
                .where(
                    SocialAccount.id == oauth_state.reconnect_account_id,
                    SocialAccount.user_id == user_id,
                    SocialAccount.platform == oauth_state.platform,
                )
                .with_for_update()
            )
            if account is None:
                raise SocialOAuthError("account_not_found")
            if account.external_account_id != candidate.external_account_id:
                raise SocialOAuthError("reauthorize_identity_mismatch")
        else:
            account = await self.session.scalar(
                select(SocialAccount)
                .where(
                    SocialAccount.user_id == user_id,
                    SocialAccount.platform == oauth_state.platform,
                    SocialAccount.external_account_id == candidate.external_account_id,
                )
                .with_for_update()
            )
        if account is None:
            account = SocialAccount(
                user_id=user_id,
                platform=oauth_state.platform,
                external_account_id=candidate.external_account_id,
                account_name=candidate.account_name,
                username=candidate.username,
                encrypted_access_token=candidate.encrypted_access_token,
                encrypted_refresh_token=candidate.encrypted_refresh_token,
                token_type=candidate.token_type,
                scopes=candidate.scopes,
                token_expires_at=candidate.token_expires_at,
                refresh_token_expires_at=candidate.refresh_token_expires_at,
                account_type=candidate.account_type,
                profile_image_url=candidate.profile_image_url,
                metadata_json=candidate.metadata_json,
                is_active=True,
                connection_status="CONNECTED",
                connected_at=now,
                last_synced_at=now,
            )
            self.session.add(account)
        else:
            account.account_name = candidate.account_name
            account.username = candidate.username
            account.encrypted_access_token = candidate.encrypted_access_token
            if candidate.encrypted_refresh_token:
                account.encrypted_refresh_token = candidate.encrypted_refresh_token
                account.refresh_token_expires_at = candidate.refresh_token_expires_at
            account.token_type = candidate.token_type
            account.scopes = candidate.scopes
            account.token_expires_at = candidate.token_expires_at
            account.account_type = candidate.account_type
            account.profile_image_url = candidate.profile_image_url
            account.metadata_json = candidate.metadata_json
            account.is_active = True
            account.connection_status = "CONNECTED"
            account.connection_error = None
            account.connected_at = account.connected_at or now
            account.disconnected_at = None
            account.last_synced_at = now

        await self.session.delete(candidate)
        await self.session.commit()
        await self.session.refresh(account)
        return account

    async def disconnect(self, user_id: UUID, account_id: UUID) -> SocialAccount:
        account = await self.session.scalar(
            select(SocialAccount)
            .where(SocialAccount.id == account_id, SocialAccount.user_id == user_id)
            .with_for_update()
        )
        if account is None:
            raise SocialOAuthError("account_not_found")
        if account.encrypted_access_token:
            try:
                await self._revoke_provider_token(account)
            except (SocialOAuthError, httpx.HTTPError, ValueError):
                account.connection_error = "REVOCATION_FAILED"
            else:
                account.connection_error = None
        account.encrypted_access_token = None
        account.encrypted_refresh_token = None
        account.is_active = False
        account.connection_status = "DISCONNECTED"
        account.disconnected_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(account)
        return account

    async def _revoke_provider_token(self, account: SocialAccount) -> None:
        settings = self.settings
        access = decrypt_social_secret(account.encrypted_access_token or "")
        refresh = (
            decrypt_social_secret(account.encrypted_refresh_token)
            if account.encrypted_refresh_token
            else access
        )
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            if account.platform in (SocialPlatformName.FACEBOOK, SocialPlatformName.INSTAGRAM):
                response = await client.delete(
                    f"https://graph.facebook.com/{settings.facebook_graph_api_version}/me/permissions",
                    params={"access_token": refresh},
                )
            elif account.platform == SocialPlatformName.TIKTOK:
                response = await client.post(
                    "https://open.tiktokapis.com/v2/oauth/revoke/",
                    data={
                        "client_key": settings.tiktok_client_key,
                        "client_secret": settings.tiktok_client_secret,
                        "token": access,
                    },
                )
            else:
                response = await client.post(
                    "https://oauth2.googleapis.com/revoke",
                    data={"token": refresh},
                )
            if response.is_error:
                raise SocialOAuthError("revocation_failed")

    async def validate(self, user_id: UUID, account_id: UUID) -> SocialAccount:
        account = await self.session.scalar(
            select(SocialAccount)
            .where(SocialAccount.id == account_id, SocialAccount.user_id == user_id)
            .with_for_update()
        )
        if account is None:
            raise SocialOAuthError("account_not_found")
        if not account.is_active or not account.encrypted_access_token:
            raise SocialOAuthError("account_disconnected")
        try:
            await self._refresh_if_needed(account)
            await self._validate_provider_identity(account)
        except SocialOAuthError as exc:
            account.connection_status = "REAUTH_REQUIRED" if exc.category in {
                "provider_unauthorized", "refresh_failed", "identity_mismatch"
            } else "ERROR"
            account.connection_error = exc.category
            account.last_validated_at = datetime.now(timezone.utc)
            await self.session.commit()
        except ValueError:
            account.connection_status = "REAUTH_REQUIRED"
            account.connection_error = "token_decryption_failed"
            account.last_validated_at = datetime.now(timezone.utc)
            await self.session.commit()
        except httpx.HTTPError:
            account.connection_status = "ERROR"
            account.connection_error = "provider_unavailable"
            account.last_validated_at = datetime.now(timezone.utc)
            await self.session.commit()
        else:
            account.connection_status = "CONNECTED"
            account.connection_error = None
            account.last_validated_at = datetime.now(timezone.utc)
            await self.session.commit()
        await self.session.refresh(account)
        return account

    async def _refresh_if_needed(self, account: SocialAccount) -> None:
        now = datetime.now(timezone.utc)
        if account.platform in (SocialPlatformName.FACEBOOK, SocialPlatformName.INSTAGRAM):
            access_expiring = (
                account.token_expires_at is not None
                and account.token_expires_at <= now + timedelta(minutes=5)
            )
            refresh_expiring = (
                account.refresh_token_expires_at is not None
                and account.refresh_token_expires_at <= now + timedelta(hours=24)
            )
            if not access_expiring and not refresh_expiring:
                return
        elif (
            account.token_expires_at is None
            or account.token_expires_at > now + timedelta(minutes=5)
        ):
            return
        if not account.encrypted_refresh_token:
            raise SocialOAuthError("refresh_failed")
        refresh_token = decrypt_social_secret(account.encrypted_refresh_token)
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            if account.platform == SocialPlatformName.TIKTOK:
                payload = await self._checked_json(await client.post(
                    "https://open.tiktokapis.com/v2/oauth/token/",
                    data={
                        "client_key": self.settings.tiktok_client_key,
                        "client_secret": self.settings.tiktok_client_secret,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                ))
                new_refresh = payload.get("refresh_token") or refresh_token
                access = payload.get("access_token")
                if not access:
                    raise SocialOAuthError("refresh_failed")
                account.encrypted_access_token = encrypt_social_secret(access)
                account.encrypted_refresh_token = encrypt_social_secret(new_refresh)
                account.token_expires_at = self._expires_at(payload.get("expires_in"))
                refresh_expiry = self._expires_at(payload.get("refresh_expires_in"))
                if refresh_expiry:
                    account.refresh_token_expires_at = refresh_expiry
            elif account.platform == SocialPlatformName.YOUTUBE:
                payload = await self._checked_json(await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": self.settings.youtube_client_id,
                        "client_secret": self.settings.youtube_client_secret,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                ))
                access = payload.get("access_token")
                if not access:
                    raise SocialOAuthError("refresh_failed")
                account.encrypted_access_token = encrypt_social_secret(access)
                account.encrypted_refresh_token = encrypt_social_secret(
                    payload.get("refresh_token") or refresh_token
                )
                account.token_expires_at = self._expires_at(payload.get("expires_in"))
            else:
                await self._refresh_meta_account(client, account, refresh_token)
        account.last_refreshed_at = datetime.now(timezone.utc)

    async def _refresh_meta_account(
        self,
        client: httpx.AsyncClient,
        account: SocialAccount,
        user_token: str,
    ) -> None:
        is_instagram = account.platform == SocialPlatformName.INSTAGRAM
        app_id = (self.settings.instagram_app_id if is_instagram else "") or self.settings.facebook_app_id
        app_secret = (self.settings.instagram_app_secret if is_instagram else "") or self.settings.facebook_app_secret
        graph = f"https://graph.facebook.com/{self.settings.facebook_graph_api_version}"
        payload = await self._checked_json(await client.get(
            f"{graph}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": user_token,
            },
        ))
        new_user_token = payload.get("access_token")
        if not new_user_token:
            raise SocialOAuthError("refresh_failed")
        fields = "id,name,access_token"
        if is_instagram:
            fields += ",instagram_business_account{id,username,name,profile_picture_url}"
        pages = await self._checked_json(await client.get(
            f"{graph}/me/accounts",
            params={"access_token": new_user_token, "fields": fields, "limit": 100},
        ))
        for page in pages.get("data", []):
            if not isinstance(page, dict):
                continue
            match_id = page.get("id")
            if is_instagram:
                instagram = page.get("instagram_business_account") or {}
                if not isinstance(instagram, dict):
                    continue
                match_id = instagram.get("id")
            if str(match_id) == account.external_account_id and page.get("access_token"):
                account.encrypted_access_token = encrypt_social_secret(page["access_token"])
                account.encrypted_refresh_token = encrypt_social_secret(new_user_token)
                account.token_expires_at = None
                account.refresh_token_expires_at = self._expires_at(payload.get("expires_in"))
                return
        raise SocialOAuthError("refresh_failed")

    async def _validate_provider_identity(self, account: SocialAccount) -> None:
        access = decrypt_social_secret(account.encrypted_access_token or "")
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            if account.platform in (SocialPlatformName.FACEBOOK, SocialPlatformName.INSTAGRAM):
                fields = "id,name" if account.platform == SocialPlatformName.FACEBOOK else "id,username,name"
                url = (
                    f"https://graph.facebook.com/{self.settings.facebook_graph_api_version}/"
                    f"{account.external_account_id}"
                )
                response = await client.get(url, params={"fields": fields, "access_token": access})
                payload = await self._checked_json(response)
                actual_id = payload.get("id")
            elif account.platform == SocialPlatformName.TIKTOK:
                response = await client.get(
                    "https://open.tiktokapis.com/v2/user/info/",
                    params={"fields": "open_id"},
                    headers={"Authorization": f"Bearer {access}"},
                )
                payload = await self._checked_json(response)
                provider_error = payload.get("error") or {}
                if not isinstance(provider_error, dict):
                    raise SocialOAuthError("provider_response_invalid")
                if provider_error.get("code") not in (None, "ok"):
                    raise SocialOAuthError("provider_request_failed")
                actual_id = payload.get("data", {}).get("user", {}).get("open_id")
            else:
                response = await client.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={"part": "id", "mine": "true", "maxResults": 50},
                    headers={"Authorization": f"Bearer {access}"},
                )
                payload = await self._checked_json(response)
                channel_ids = {item.get("id") for item in payload.get("items", [])}
                if account.external_account_id not in channel_ids:
                    raise SocialOAuthError("identity_mismatch")
                return
            if str(actual_id) != account.external_account_id:
                raise SocialOAuthError("identity_mismatch")

    async def cleanup_expired_oauth(self) -> int:
        result = await self.session.execute(
            delete(SocialOAuthState).where(
                SocialOAuthState.expires_at <= datetime.now(timezone.utc)
            )
        )
        await self.session.commit()
        return int(result.rowcount or 0)

    async def refresh_expiring_accounts(self) -> int:
        now = datetime.now(timezone.utc)
        result = await self.session.execute(
            select(SocialAccount.id)
            .where(
                SocialAccount.is_active.is_(True),
                SocialAccount.connection_status == "CONNECTED",
                (
                    SocialAccount.token_expires_at <= now + timedelta(hours=24)
                ) | (
                    SocialAccount.refresh_token_expires_at <= now + timedelta(hours=24)
                ),
            )
            .order_by(SocialAccount.token_expires_at.asc().nullsfirst())
            .limit(100)
        )
        account_ids = list(result.scalars().all())
        refreshed = 0
        for account_id in account_ids:
            account = await self.session.scalar(
                select(SocialAccount)
                .where(
                    SocialAccount.id == account_id,
                    SocialAccount.is_active.is_(True),
                    SocialAccount.connection_status == "CONNECTED",
                )
                .with_for_update(skip_locked=True)
            )
            if account is None:
                continue
            try:
                await self._refresh_if_needed(account)
            except SocialOAuthError as exc:
                account.connection_status = "REAUTH_REQUIRED" if exc.category in {
                    "provider_unauthorized", "refresh_failed"
                } else "ERROR"
                account.connection_error = exc.category
            except ValueError:
                account.connection_status = "REAUTH_REQUIRED"
                account.connection_error = "token_decryption_failed"
            except httpx.HTTPError:
                account.connection_status = "ERROR"
                account.connection_error = "provider_unavailable"
            else:
                if account.last_refreshed_at and account.last_refreshed_at >= now:
                    refreshed += 1
            await self.session.commit()
        return refreshed

    async def validate_stale_accounts(self, limit: int = 100) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        result = await self.session.execute(
            select(SocialAccount.id)
            .where(
                SocialAccount.is_active.is_(True),
                SocialAccount.connection_status.in_(("CONNECTED", "ERROR")),
                (SocialAccount.last_validated_at.is_(None)) | (SocialAccount.last_validated_at < cutoff),
            )
            .order_by(SocialAccount.last_validated_at.asc().nullsfirst())
            .limit(limit)
        )
        account_ids = list(result.scalars().all())
        for account_id in account_ids:
            account = await self.session.scalar(
                select(SocialAccount)
                .where(SocialAccount.id == account_id, SocialAccount.is_active.is_(True))
                .with_for_update(skip_locked=True)
            )
            if account is None or not account.encrypted_access_token:
                continue
            try:
                await self._refresh_if_needed(account)
                await self._validate_provider_identity(account)
            except SocialOAuthError as exc:
                account.connection_status = "REAUTH_REQUIRED" if exc.category in {
                    "provider_unauthorized", "refresh_failed", "identity_mismatch"
                } else "ERROR"
                account.connection_error = exc.category
            except ValueError:
                account.connection_status = "REAUTH_REQUIRED"
                account.connection_error = "token_decryption_failed"
            except httpx.HTTPError:
                account.connection_status = "ERROR"
                account.connection_error = "provider_unavailable"
            else:
                account.connection_status = "CONNECTED"
                account.connection_error = None
            account.last_validated_at = datetime.now(timezone.utc)
            await self.session.commit()
        return len(account_ids)

    def callback_redirect(self, transaction_id: UUID | None, error: str | None = None) -> str:
        base_url = self._base_url()
        params: dict[str, str] = {}
        if transaction_id:
            params["transaction"] = str(transaction_id)
        if error:
            params["oauth_error"] = error
        return f"{base_url}/social-accounts?{urlencode(params)}"
