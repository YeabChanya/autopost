from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.models.auth import RoleName


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_password(self):
        if len(self.password) < 12:
            raise ValueError("Password must contain at least 12 characters")
        if not any(character.isupper() for character in self.password):
            raise ValueError("Password must contain an uppercase character")
        if not any(character.isdigit() for character in self.password):
            raise ValueError("Password must contain a digit")
        return self


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    is_active: bool
    last_login_at: datetime | None = None
    role: RoleName
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def flatten_role(cls, value):
        if isinstance(value, dict):
            return value
        role = getattr(value, "role", None)
        if role is not None and not isinstance(role, RoleName):
            return {
                "id": value.id,
                "email": value.email,
                "full_name": value.full_name,
                "is_active": value.is_active,
                "last_login_at": getattr(value, "last_login_at", None),
                "role": role.name,
                "created_at": value.created_at,
            }
        return value


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: RoleName


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
