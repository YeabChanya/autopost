from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.social import SocialPlatformName


class SocialAccountConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: SocialPlatformName


class SocialAccountConnectResponse(BaseModel):
    authorization_url: str


class SocialAccountSelect(BaseModel):
    candidate_id: UUID


class SocialAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    platform: SocialPlatformName
    external_account_id: str
    account_name: str
    username: str | None
    account_type: str | None
    profile_image_url: str | None
    is_active: bool
    connection_status: str
    connection_error: str | None
    scopes: list[str]
    token_expires_at: datetime | None
    refresh_token_expires_at: datetime | None
    last_synced_at: datetime | None
    connected_at: datetime | None
    last_validated_at: datetime | None
    last_refreshed_at: datetime | None
    metadata_json: dict[str, Any]
    created_at: datetime


class SocialOAuthCandidateResponse(BaseModel):
    id: UUID
    platform: SocialPlatformName
    external_account_id: str
    account_name: str
    username: str | None
    account_type: str | None
    profile_image_url: str | None
    scopes: list[str]
    token_expires_at: datetime | None
    refresh_token_expires_at: datetime | None
    metadata_json: dict[str, Any]
