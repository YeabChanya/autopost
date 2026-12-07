from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.core.encryption import decrypt_social_secret
from app.services.social.service import SocialAccountService
from app.services.publishing.types import (
    PublisherContext,
    PublishingError,
    PublishingOutcome,
)


class BaseSocialPublisher(ABC):
    platform: str
    supported_content_types: frozenset[str]
    required_scopes: frozenset[str]

    def __init__(self, context: PublisherContext) -> None:
        self.context = context

    def validate_account(self) -> None:
        account = self.context.account
        if not account.is_active or account.connection_status != "CONNECTED":
            raise PublishingError("social_account_not_connected")
        if not account.encrypted_access_token:
            raise PublishingError("social_account_token_missing")
        if account.platform.value != self.platform:
            raise PublishingError("social_account_platform_mismatch")
        scopes = {scope.casefold() for scope in (account.scopes or [])}
        if not self.required_scopes.issubset(scopes):
            raise PublishingError("publishing_permission_missing")

    def validate_content(self) -> None:
        content_type = self.context.job.content_payload.get("content_type")
        if content_type not in self.supported_content_types:
            raise PublishingError("content_type_unsupported", unsupported=True)

    async def refresh_token(self) -> str:
        await SocialAccountService(self.context.session)._refresh_if_needed(
            self.context.account
        )
        await self.context.session.commit()
        encrypted = self.context.account.encrypted_access_token
        if not encrypted:
            raise PublishingError("social_account_token_missing")
        self.context.access_token = decrypt_social_secret(encrypted)
        return self.context.access_token

    def validate_media_count(self, minimum: int, maximum: int) -> None:
        if not minimum <= len(self.context.media) <= maximum:
            raise PublishingError("media_count_unsupported", unsupported=True)

    @abstractmethod
    async def upload_media(self, client: httpx.AsyncClient) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def publish_post(self, client: httpx.AsyncClient) -> PublishingOutcome:
        raise NotImplementedError

    async def get_publish_status(
        self,
        client: httpx.AsyncClient,
        processing_id: str,
        processing_data: dict[str, Any],
    ) -> PublishingOutcome:
        raise PublishingError("provider_status_not_supported")

    async def delete_post(self, client: httpx.AsyncClient, external_post_id: str) -> bool:
        raise PublishingError("provider_delete_not_supported", unsupported=True)


async def request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    ambiguous_on_timeout: bool = False,
    **kwargs: Any,
) -> tuple[httpx.Response, dict[str, Any]]:
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.TimeoutException:
        raise PublishingError(
            "provider_request_timeout",
            retryable=not ambiguous_on_timeout,
            ambiguous=ambiguous_on_timeout,
        ) from None
    except httpx.NetworkError:
        raise PublishingError(
            "provider_network_error",
            retryable=not ambiguous_on_timeout,
            ambiguous=ambiguous_on_timeout,
        ) from None

    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    if response.is_error:
        raise _response_error(response.status_code, payload, ambiguous_on_timeout)

    provider_error = payload.get("error")
    if isinstance(provider_error, dict):
        code = str(provider_error.get("code") or "")
        if code and code.casefold() not in {"ok", "success"}:
            if code in {"rate_limit_exceeded", "internal_error"}:
                raise PublishingError(code, retryable=True)
            if code in {"access_token_invalid", "scope_not_authorized"}:
                raise PublishingError(code)
            raise PublishingError("provider_rejected_request")
    return response, payload


def _response_error(
    status_code: int,
    payload: dict[str, Any],
    ambiguous_on_timeout: bool,
) -> PublishingError:
    error = payload.get("error")
    provider_code = ""
    if isinstance(error, dict):
        provider_code = str(error.get("code") or error.get("type") or "")
        errors = error.get("errors")
        if isinstance(errors, list):
            provider_reasons = {
                item.get("reason")
                for item in errors
                if isinstance(item, dict) and isinstance(item.get("reason"), str)
            }
            if provider_reasons & {
                "quotaExceeded",
                "dailyLimitExceeded",
                "userRateLimitExceeded",
            }:
                return PublishingError("provider_quota_exceeded")
    elif isinstance(error, str):
        provider_code = error

    if status_code == 429:
        return PublishingError("provider_rate_limited", retryable=True)
    if status_code >= 500:
        if ambiguous_on_timeout:
            return PublishingError("provider_result_ambiguous", ambiguous=True)
        return PublishingError("provider_unavailable", retryable=True)
    if provider_code in {"4", "17", "32", "613"}:
        return PublishingError("provider_rate_limited", retryable=True)
    if status_code in (401, 403):
        return PublishingError(
            "provider_permission_denied" if status_code == 403 else "provider_token_invalid"
        )
    if ambiguous_on_timeout and status_code in (408, 409):
        return PublishingError("provider_result_ambiguous", ambiguous=True)
    if provider_code.casefold() in {
        "quotaexceeded",
        "dailylimitexceeded",
        "userratelimitexceeded",
        "rate_limit_exceeded",
    }:
        return PublishingError("provider_quota_exceeded")
    return PublishingError("provider_rejected_request")
