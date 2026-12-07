from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.permissions import require_roles
from app.models.auth import RoleName, User

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/statistics")
async def statistics(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN, RoleName.EDITOR, RoleName.VIEWER)),
) -> dict:
    user_count = await session.scalar(select(func.count()).select_from(User))
    active_users = await session.scalar(
        select(func.count()).select_from(User).where(User.is_active.is_(True))
    )
    return {
        "total_posts": 0,
        "total_published": 0,
        "scheduled_posts": 0,
        "failed_posts": 0,
        "connected_accounts": 0,
        "publishing_success_rate": 0,
        "total_users": user_count or 0,
        "active_users": active_users or 0,
    }


@router.get("/activities")
async def activities(
    _: User = Depends(require_roles(RoleName.SUPER_ADMIN, RoleName.ADMIN, RoleName.EDITOR, RoleName.VIEWER)),
) -> dict[str, list]:
    return {"activities": []}
