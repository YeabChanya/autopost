from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PublishingLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    status: str
    message: str
    details: dict[str, Any]
    created_at: datetime


class PublishingJobResponse(BaseModel):
    id: UUID
    source_post_key: str
    platform: str
    social_account_id: UUID
    account_name: str
    content_type: str
    caption: str
    status: str
    scheduled_at: datetime
    retry_count: int
    attempt_count: int
    error_code: str | None
    error_message: str | None
    external_post_id: str | None
    external_post_url: str | None
    started_at: datetime | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PublishingJobDetailResponse(PublishingJobResponse):
    logs: list[PublishingLogResponse]


class PublishingJobPage(BaseModel):
    items: list[PublishingJobResponse]
    total: int
    limit: int
    offset: int


class TikTokOptionsResponse(BaseModel):
    privacy_level_options: list[str]
    max_video_post_duration_sec: int | None = None
    comment_disabled: bool | None = None
    duet_disabled: bool | None = None
    stitch_disabled: bool | None = None


class TikTokApprovalRequest(BaseModel):
    privacy_level: str = Field(min_length=1, max_length=80)
    user_consented: bool
    disable_comment: bool = False
    disable_duet: bool = False
    disable_stitch: bool = False
    brand_content_toggle: bool = False
    brand_organic_toggle: bool = False
    is_aigc: bool = False
