from fastapi import APIRouter, Depends, Cookie, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.auth import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth.service import AuthService
from app.core.config import get_settings

router = APIRouter(prefix="/auth", tags=["authentication"])


def user_response(user: User) -> UserResponse:
    return UserResponse.model_validate(
        {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "is_active": user.is_active,
            "last_login_at": getattr(user, "last_login_at", None),
            "role": user.role.name,
            "created_at": user.created_at,
        }
    )


def set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        max_age=settings.jwt_refresh_token_expire_days * 24 * 60 * 60,
        path="/api/v1/auth",
    )


@router.post("/register", response_model=AuthResponse)
async def register(
    payload: RegisterRequest,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> AuthResponse:
    access_token, refresh_token, user = await AuthService(session).register(
        payload.email, payload.full_name, payload.password
    )
    result = AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=user_response(user),
    )
    set_refresh_cookie(response, refresh_token)
    return result


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> AuthResponse:
    access_token, refresh_token, user = await AuthService(session).login(payload.email, payload.password)
    result = AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=user_response(user),
    )
    set_refresh_cookie(response, refresh_token)
    return result


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    payload: RefreshRequest | None = None,
    refresh_token: str | None = Cookie(default=None),
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    raw_refresh = (payload.refresh_token if payload else None) or refresh_token
    if not raw_refresh:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is required")
    access_token, rotated_refresh, _ = await AuthService(session).refresh(raw_refresh)
    set_refresh_cookie(response, rotated_refresh)
    return TokenResponse(access_token=access_token, refresh_token=rotated_refresh)


@router.post("/logout")
async def logout(
    response: Response,
    payload: RefreshRequest | None = None,
    refresh_token: str | None = Cookie(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    raw_refresh = (payload.refresh_token if payload else None) or refresh_token
    if raw_refresh:
        await AuthService(session).logout(raw_refresh)
    response.delete_cookie(
        "refresh_token",
        path="/api/v1/auth",
        secure=settings.app_env == "production",
        httponly=True,
        samesite="lax",
    )
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return user_response(current_user)
