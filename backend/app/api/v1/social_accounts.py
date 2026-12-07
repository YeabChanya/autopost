from uuid import UUID
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.auth import User
from app.models.social import SocialPlatformName
from app.schemas.social import (
    SocialAccountConnect,
    SocialAccountConnectResponse,
    SocialAccountResponse,
    SocialAccountSelect,
    SocialOAuthCandidateResponse,
)
from app.services.social.service import SocialAccountService, SocialOAuthError

router = APIRouter(prefix="/social-accounts", tags=["social-accounts"])

_BAD_REQUEST_ERRORS = {
    "invalid_state",
    "invalid_or_expired_state",
    "authorization_denied",
    "authorization_code_missing",
    "oauth_transaction_expired",
    "oauth_candidate_not_found",
    "no_eligible_accounts",
    "insufficient_scopes",
    "account_disconnected",
    "reauthorize_identity_mismatch",
}


def _raise_api_error(exc: SocialOAuthError) -> NoReturn:
    if exc.category == "account_not_found":
        raise HTTPException(status_code=404, detail="Social account not found") from exc
    if exc.category in _BAD_REQUEST_ERRORS:
        raise HTTPException(status_code=400, detail=exc.category) from exc
    if exc.category == "provider_not_configured":
        raise HTTPException(status_code=503, detail="Provider OAuth is not configured") from exc
    if exc.category == "oauth_public_base_url_invalid":
        raise HTTPException(status_code=503, detail="OAuth public URL is not configured correctly") from exc
    if exc.category == "unsupported_provider":
        raise HTTPException(status_code=422, detail="Unsupported social provider") from exc
    raise HTTPException(status_code=502, detail="Social provider operation failed") from exc


@router.get("", response_model=list[SocialAccountResponse])
async def list_accounts(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SocialAccountResponse]:
    accounts = await SocialAccountService(session).list_accounts(current_user.id)
    return [SocialAccountResponse.model_validate(account) for account in accounts]


@router.get("/{platform}/callback")
async def provider_callback(
    platform: str,
    state: str | None = Query(default=None, max_length=512),
    code: str | None = Query(default=None, max_length=4000),
    error: str | None = Query(default=None, max_length=200),
    session: AsyncSession = Depends(get_db),
) -> Response:
    service = SocialAccountService(session)
    transaction_id: UUID | None = None
    category: str | None = None
    try:
        selected_platform = SocialPlatformName(platform.upper())
        if state is None:
            raise SocialOAuthError("invalid_state")
        transaction_id = await service.handle_callback(
            selected_platform,
            state,
            code,
            error,
        )
    except (ValueError, SocialOAuthError) as exc:
        category = exc.category if isinstance(exc, SocialOAuthError) else "unsupported_provider"
        await session.rollback()
    try:
        redirect_url = service.callback_redirect(transaction_id, category)
    except SocialOAuthError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "OAuth callback URL is not configured"},
            headers={"Cache-Control": "no-store"},
        )
    return RedirectResponse(
        redirect_url,
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/connect", response_model=SocialAccountConnectResponse)
async def connect_account(
    payload: SocialAccountConnect,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountConnectResponse:
    try:
        authorization_url = await SocialAccountService(session).start_connect(
            current_user.id,
            payload.platform,
        )
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return SocialAccountConnectResponse(authorization_url=authorization_url)


@router.get("/pending/{transaction_id}", response_model=list[SocialOAuthCandidateResponse])
async def list_candidates(
    transaction_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SocialOAuthCandidateResponse]:
    try:
        platform, candidates = await SocialAccountService(session).list_candidates(
            current_user.id,
            transaction_id,
        )
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return [
        SocialOAuthCandidateResponse(
            id=candidate.id,
            platform=platform,
            external_account_id=candidate.external_account_id,
            account_name=candidate.account_name,
            username=candidate.username,
            account_type=candidate.account_type,
            profile_image_url=candidate.profile_image_url,
            scopes=candidate.scopes,
            token_expires_at=candidate.token_expires_at,
            refresh_token_expires_at=candidate.refresh_token_expires_at,
            metadata_json=candidate.metadata_json,
        )
        for candidate in candidates
    ]


@router.post(
    "/pending/{transaction_id}/select",
    response_model=SocialAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
async def select_candidate(
    transaction_id: UUID,
    payload: SocialAccountSelect,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountResponse:
    try:
        account = await SocialAccountService(session).select_candidate(
            current_user.id,
            transaction_id,
            payload.candidate_id,
        )
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return SocialAccountResponse.model_validate(account)


@router.get("/{account_id}", response_model=SocialAccountResponse)
async def get_account(
    account_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountResponse:
    account = await SocialAccountService(session).get_account(current_user.id, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Social account not found")
    return SocialAccountResponse.model_validate(account)


@router.post("/{account_id}/validate", response_model=SocialAccountResponse)
async def validate_account(
    account_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountResponse:
    try:
        account = await SocialAccountService(session).validate(current_user.id, account_id)
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return SocialAccountResponse.model_validate(account)


@router.post("/{account_id}/reauthorize", response_model=SocialAccountConnectResponse)
async def reauthorize_account(
    account_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountConnectResponse:
    service = SocialAccountService(session)
    account = await service.get_account(current_user.id, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Social account not found")
    try:
        authorization_url = await service.start_connect(
            current_user.id,
            account.platform,
            reconnect_account_id=account.id,
        )
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return SocialAccountConnectResponse(authorization_url=authorization_url)


@router.delete("/{account_id}", response_model=SocialAccountResponse)
async def disconnect_account(
    account_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SocialAccountResponse:
    try:
        account = await SocialAccountService(session).disconnect(current_user.id, account_id)
    except SocialOAuthError as exc:
        _raise_api_error(exc)
    return SocialAccountResponse.model_validate(account)
