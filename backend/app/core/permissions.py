from fastapi import Depends, HTTPException, status

from app.api.dependencies import get_current_user
from app.models.auth import RoleName, User


def require_roles(*allowed_roles: RoleName):
    async def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.name not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return dependency
