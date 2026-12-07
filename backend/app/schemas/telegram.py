from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.telegram import TelegramSourceType


class TelegramBotCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    token: str = Field(min_length=20, max_length=500)


class TelegramBotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    token: str | None = Field(default=None, min_length=20, max_length=500)


class TelegramWebhookUpdate(BaseModel):
    update_id: int = Field(ge=0)


class TelegramBotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    webhook_id: UUID
    webhook_url: str | None
    bot_username: str | None
    bot_identity: dict[str, Any] | None
    is_verified: bool
    is_active: bool
    connection_status: str
    connection_error: str | None
    last_verified_at: datetime | None
    created_at: datetime


class TelegramSourceCreate(BaseModel):
    bot_id: UUID
    telegram_chat_id: int
    title: str | None = Field(default=None, max_length=300)
    username: str | None = Field(default=None, max_length=200)
    source_type: TelegramSourceType
    description: str | None = Field(default=None, max_length=2000)


class TelegramSourceUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    username: str | None = Field(default=None, max_length=200)
    source_type: TelegramSourceType | None = None
    description: str | None = Field(default=None, max_length=2000)


class TelegramSourceStatus(BaseModel):
    is_active: bool


class TelegramSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bot_id: UUID
    telegram_chat_id: int
    title: str
    username: str | None
    source_type: TelegramSourceType
    description: str | None
    is_active: bool
    connection_status: str
    connection_error: str | None
    last_message_at: datetime | None
    created_at: datetime


class TelegramMediaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    telegram_file_id: str
    telegram_file_unique_id: str
    file_name: str | None
    mime_type: str | None
    file_size: int | None
    media_type: str
    metadata_json: dict[str, Any]
    processing_status: str
    processing_error: str | None


class TelegramMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_id: UUID
    telegram_message_id: int
    telegram_update_id: int
    message_type: str
    text: str | None
    caption: str | None
    media_group_id: str | None
    media_metadata: dict[str, Any]
    telegram_message_date: datetime
    collected_at: datetime
    processing_status: str
    processing_error: str | None
    media: list[TelegramMediaResponse]
