from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.models.auth import RoleName


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: RoleName | None = None
    is_active: bool | None = None


class UserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: RoleName = RoleName.VIEWER
