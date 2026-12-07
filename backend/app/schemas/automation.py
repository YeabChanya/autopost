from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.social import SocialPlatformName

ContentType = Literal["TEXT", "PHOTO", "ALBUM", "VIDEO", "DOCUMENT"]
CaptionMode = Literal["ORIGINAL", "CUSTOM", "PREFIX_SUFFIX", "TEMPLATE"]
HashtagMode = Literal["APPEND", "REPLACE", "REMOVE"]


class AutomationConditions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_types: list[ContentType] = Field(min_length=1, max_length=5)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    text_contains: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def unique_filters(self) -> "AutomationConditions":
        if len(set(self.content_types)) != len(self.content_types):
            raise ValueError("Content types must be unique")
        if len(set(self.source_ids)) != len(self.source_ids):
            raise ValueError("Telegram sources must be unique")
        return self


class AutomationDestinationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    social_account_id: UUID
    is_enabled: bool = True
    caption_mode: CaptionMode = "ORIGINAL"
    caption_template: str | None = Field(default=None, max_length=5000)
    caption_prefix: str | None = Field(default=None, max_length=2000)
    caption_suffix: str | None = Field(default=None, max_length=2000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    hashtag_mode: HashtagMode = "APPEND"

    @field_validator("hashtags")
    @classmethod
    def validate_hashtags(cls, values: list[str]) -> list[str]:
        if any(len(value) > 100 for value in values):
            raise ValueError("Hashtags must be at most 100 characters")
        return values


class AutomationRuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    trigger_type: Literal["NEW_TELEGRAM_POST"] = "NEW_TELEGRAM_POST"
    conditions: AutomationConditions
    priority: int = Field(default=0, ge=-1000, le=1000)
    publishing_delay_seconds: int = Field(default=0, ge=0, le=31_536_000)
    automatic_publishing: bool = True
    is_active: bool = True
    destinations: list[AutomationDestinationInput] = Field(min_length=1, max_length=20)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if len(value.strip()) < 2:
            raise ValueError("Rule name must contain at least two non-space characters")
        return value.strip()

    @model_validator(mode="after")
    def unique_destinations(self) -> "AutomationRuleCreate":
        ids = [destination.social_account_id for destination in self.destinations]
        if len(set(ids)) != len(ids):
            raise ValueError("Destination accounts must be unique")
        for destination in self.destinations:
            if destination.caption_mode in {"CUSTOM", "TEMPLATE"} and not destination.caption_template:
                raise ValueError("Custom captions and templates require caption_template")
            if destination.caption_mode == "PREFIX_SUFFIX" and not (
                destination.caption_prefix or destination.caption_suffix
            ):
                raise ValueError("Prefix/suffix captions require a prefix or suffix")
            if destination.caption_mode == "TEMPLATE":
                validate_caption_template(destination.caption_template or "")
        return self


class AutomationRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    trigger_type: Literal["NEW_TELEGRAM_POST"] | None = None
    conditions: AutomationConditions | None = None
    priority: int | None = Field(default=None, ge=-1000, le=1000)
    publishing_delay_seconds: int | None = Field(default=None, ge=0, le=31_536_000)
    automatic_publishing: bool | None = None
    is_active: bool | None = None
    destinations: list[AutomationDestinationInput] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def reject_null_non_nullable_values(self) -> "AutomationRuleUpdate":
        nullable = {"description"}
        for field in self.model_fields_set - nullable:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.name is not None and len(self.name.strip()) < 2:
            raise ValueError("Rule name must contain at least two non-space characters")
        return self

    @model_validator(mode="after")
    def validate_destinations(self) -> "AutomationRuleUpdate":
        if self.destinations is None:
            return self
        ids = [destination.social_account_id for destination in self.destinations]
        if len(set(ids)) != len(ids):
            raise ValueError("Destination accounts must be unique")
        for destination in self.destinations:
            if destination.caption_mode in {"CUSTOM", "TEMPLATE"} and not destination.caption_template:
                raise ValueError("Custom captions and templates require caption_template")
            if destination.caption_mode == "PREFIX_SUFFIX" and not (
                destination.caption_prefix or destination.caption_suffix
            ):
                raise ValueError("Prefix/suffix captions require a prefix or suffix")
            if destination.caption_mode == "TEMPLATE":
                validate_caption_template(destination.caption_template or "")
        return self


class AutomationRuleToggle(BaseModel):
    is_active: bool


class AutomationDestinationResponse(BaseModel):
    id: UUID
    social_account_id: UUID
    platform: SocialPlatformName
    account_name: str
    username: str | None
    connection_status: str
    is_active: bool
    is_enabled: bool
    has_publish_permission: bool
    missing_permissions: list[str]
    caption_mode: CaptionMode
    caption_template: str | None
    caption_prefix: str | None
    caption_suffix: str | None
    hashtags: list[str]
    hashtag_mode: HashtagMode


class AutomationRuleResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    trigger_type: str
    conditions: dict[str, Any]
    priority: int
    publishing_delay_seconds: int
    automatic_publishing: bool
    is_active: bool
    destinations: list[AutomationDestinationResponse]
    last_execution_at: datetime | None = None
    last_execution_status: str | None = None
    created_at: datetime
    updated_at: datetime


class AutomationRulePage(BaseModel):
    items: list[AutomationRuleResponse]
    total: int
    limit: int
    offset: int


class AutomationExecutionResponse(BaseModel):
    id: UUID
    automation_rule_id: UUID
    rule_name: str
    source_message_id: UUID | None
    source_post_key: str
    status: str
    matched_conditions: dict[str, Any]
    result: dict[str, Any]
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime


class AutomationExecutionPage(BaseModel):
    items: list[AutomationExecutionResponse]
    total: int
    limit: int
    offset: int


class AutomationDryRunRequest(BaseModel):
    source_message_id: UUID


class AutomationDryRunItem(BaseModel):
    rule_id: UUID
    rule_name: str
    status: str
    matched: bool
    matched_conditions: dict[str, Any]
    destinations: list[dict[str, Any]]
    warnings: list[str]


class AutomationDryRunResponse(BaseModel):
    source_message_id: UUID
    source_post_key: str
    content_type: str
    ready: bool
    items: list[AutomationDryRunItem]


class AutomationOptionsResponse(BaseModel):
    content_types: list[str]
    trigger_types: list[str]
    caption_modes: list[str]
    hashtag_modes: list[str]
    platform_content_types: dict[str, list[str]]
    required_publish_permissions: dict[str, dict[str, list[str]]]
    sources: list[dict[str, Any]]


def validate_caption_template(template: str) -> None:
    import re

    allowed = {"original_caption", "channel_name", "post_date", "hashtags"}
    placeholders = re.findall(r"\{([^{}]+)\}", template)
    if any(placeholder not in allowed for placeholder in placeholders):
        raise ValueError("Caption template contains an unsupported placeholder")
    if placeholders.count("hashtags") > 1:
        raise ValueError("Caption template may include {hashtags} only once")
    remainder = re.sub(r"\{[^{}]*\}", "", template)
    if "{" in remainder or "}" in remainder:
        raise ValueError("Caption template contains invalid braces")
