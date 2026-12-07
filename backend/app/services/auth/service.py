import hashlib
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from app.models.auth import RefreshSession, Role, RoleName, User


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def ensure_roles(self) -> dict[RoleName, Role]:
        roles: dict[RoleName, Role] = {}
        for role_name in RoleName:
            result = await self.session.execute(select(Role).where(Role.name == role_name))
            role = result.scalar_one_or_none()
            if role is None:
                role = Role(name=role_name)
                self.session.add(role)
                await self.session.flush()
            roles[role_name] = role
        await self.session.commit()
        return roles

    async def bootstrap_super_admin(self) -> None:
        settings = get_settings()
        if settings.app_env == "production":
            if (
                settings.bootstrap_super_admin_password in (None, "", "change-me-now")
                or len(settings.bootstrap_super_admin_password) < 12
            ):
                return
        roles = await self.ensure_roles()
        result = await self.session.execute(select(User).where(User.email == settings.bootstrap_super_admin_email.lower()))
        if result.scalar_one_or_none():
            return
        if not settings.bootstrap_super_admin_password or len(settings.bootstrap_super_admin_password) < 8:
            return
        user = User(
            email=settings.bootstrap_super_admin_email.lower(),
            full_name="Super Administrator",
            password_hash=hash_password(settings.bootstrap_super_admin_password),
            role=roles[RoleName.SUPER_ADMIN],
            is_active=True,
        )
        self.session.add(user)
        await self.session.commit()

    async def register(self, email: str, full_name: str, password: str) -> tuple[str, str, User]:
        settings = get_settings()
        if not settings.user_registration_enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is disabled")
        await self.ensure_roles()
        result = await self.session.execute(select(User).where(User.email == email.lower()))
        if result.scalar_one_or_none():
            raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
        role_result = await self.session.execute(select(Role).where(Role.name == RoleName.VIEWER))
        role = role_result.scalar_one()
        user = User(
            email=email.lower(),
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
        self.session.add(user)
        await self.session.flush()
        return await self._issue_tokens(user)

    async def login(self, email: str, password: str) -> tuple[str, str, User]:
        result = await self.session.execute(
            select(User).options(selectinload(User.role)).where(User.email == email.lower())
        )
        user = result.scalar_one_or_none()
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
        user.last_login_at = datetime.now(timezone.utc)
        await self.session.commit()
        return await self._issue_tokens(user)

    async def _issue_tokens(self, user: User) -> tuple[str, str, User]:
        result = await self.session.execute(select(User).options(selectinload(User.role)).where(User.id == user.id))
        user = result.scalar_one()
        access_token = create_access_token(user.id, user.role.name.value)
        raw_refresh, token_hash, expires_at = create_refresh_token()
        self.session.add(RefreshSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
        await self.session.commit()
        await self.session.refresh(user)
        return access_token, raw_refresh, user

    async def refresh(self, raw_refresh: str) -> tuple[str, str, User]:
        token_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
        result = await self.session.execute(
            select(RefreshSession)
            .options(selectinload(RefreshSession.user).selectinload(User.role))
            .where(RefreshSession.token_hash == token_hash)
        )
        session = result.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if session is not None and session.revoked_at is not None:
            other_sessions = await self.session.execute(
                select(RefreshSession).where(
                    RefreshSession.user_id == session.user_id,
                    RefreshSession.revoked_at.is_(None),
                )
            )
            for active_session in other_sessions.scalars().all():
                active_session.revoked_at = now
            await self.session.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token reuse detected")
        if (
            session is None
            or session.revoked_at is not None
            or session.expires_at <= now
            or not session.user.is_active
        ):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token is invalid or expired")
        session.revoked_at = now
        raw_refresh_new, new_hash, expires_at = create_refresh_token()
        self.session.add(
            RefreshSession(
                user_id=session.user_id,
                token_hash=new_hash,
                expires_at=expires_at,
            )
        )
        access_token = create_access_token(session.user_id, session.user.role.name.value)
        await self.session.commit()
        await self.session.refresh(session.user)
        return access_token, raw_refresh_new, session.user

    async def logout(self, raw_refresh: str) -> None:
        token_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
        result = await self.session.execute(
            select(RefreshSession).where(RefreshSession.token_hash == token_hash)
        )
        session = result.scalar_one_or_none()
        if session is not None:
            session.revoked_at = datetime.now(timezone.utc)
            await self.session.commit()
