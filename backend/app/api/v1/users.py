from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.permissions import require_roles
from app.models.auth import Role, RoleName, User
from app.schemas.auth import UserResponse
from app.schemas.users import UserCreateRequest, UserUpdateRequest
from app.core.security import hash_password
from app.api.dependencies import get_current_user

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreateRequest,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
) -> UserResponse:
    if actor.role.name != RoleName.SUPER_ADMIN and payload.role == RoleName.SUPER_ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can assign the Super Admin role")
    existing = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
    role = await session.scalar(select(Role).where(Role.name == payload.role))
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
        is_active=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return UserResponse.model_validate(user, from_attributes=True)


@router.get("", response_model=list[UserResponse])
async def list_users(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
) -> list[UserResponse]:
    result = await session.execute(select(User).options(selectinload(User.role)).order_by(User.created_at.desc()))
    return [UserResponse.model_validate(user, from_attributes=True) for user in result.scalars().all()]


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
) -> UserResponse:
    result = await session.execute(select(User).options(selectinload(User.role)).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.is_active is not None:
        if user.id == actor.id and payload.is_active is False:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account")
        if payload.is_active is False and user.role.name == RoleName.SUPER_ADMIN:
            super_admin_count = await session.scalar(
                select(func.count())
                .select_from(User)
                .join(Role)
                .where(Role.name == RoleName.SUPER_ADMIN, User.is_active.is_(True))
            )
            if (super_admin_count or 0) <= 1:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "The last active Super Admin cannot be deactivated")
        user.is_active = payload.is_active
    if payload.role is not None:
        if user.id == actor.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own role")
        if actor.role.name != RoleName.SUPER_ADMIN and payload.role == RoleName.SUPER_ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can assign the Super Admin role")
        if user.role.name == RoleName.SUPER_ADMIN:
            super_admin_count = await session.scalar(
                select(func.count())
                .select_from(User)
                .join(Role)
                .where(Role.name == RoleName.SUPER_ADMIN, User.is_active.is_(True))
            )
            if payload.role != RoleName.SUPER_ADMIN and (super_admin_count or 0) <= 1:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "The last active Super Admin cannot be reassigned")
        role_result = await session.execute(select(Role).where(Role.name == payload.role))
        role = role_result.scalar_one_or_none()
        if role is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
        user.role = role
    await session.commit()
    await session.refresh(user)
    return UserResponse.model_validate(user, from_attributes=True)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_user(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN)),
) -> None:
    user = await session.scalar(
        select(User).options(selectinload(User.role)).where(User.id == user_id)
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account")
    if user.role.name == RoleName.SUPER_ADMIN:
        super_admin_count = await session.scalar(
            select(func.count())
            .select_from(User)
            .join(Role)
            .where(Role.name == RoleName.SUPER_ADMIN, User.is_active.is_(True))
        )
        if (super_admin_count or 0) <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The last active Super Admin cannot be deactivated")
    user.is_active = False
    await session.commit()
