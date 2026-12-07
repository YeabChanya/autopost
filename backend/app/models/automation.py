from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.social import SocialAccount


class AutomationRule(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_rules"
    __table_args__ = (
        Index("ix_automation_rules_user_active_priority", "user_id", "is_active", "priority"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_type: Mapped[str] = mapped_column(String(40), nullable=False, default="NEW_TELEGRAM_POST")
    conditions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    publishing_delay_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    automatic_publishing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    destinations: Mapped[list["AutomationDestination"]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
    )


class AutomationDestination(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_destinations"
    __table_args__ = (
        UniqueConstraint(
            "automation_rule_id",
            "social_account_id",
            name="uq_automation_destination_rule_account",
        ),
        Index("ix_automation_destinations_rule_enabled", "automation_rule_id", "is_enabled"),
    )

    automation_rule_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automation_rules.id", ondelete="CASCADE"), nullable=False
    )
    social_account_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    caption_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="ORIGINAL")
    caption_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption_prefix: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption_suffix: Mapped[str | None] = mapped_column(Text, nullable=True)
    hashtags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    hashtag_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="APPEND")
    rule: Mapped[AutomationRule] = relationship(back_populates="destinations")
    social_account: Mapped[SocialAccount] = relationship()


class AutomationExecution(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_executions"
    __table_args__ = (
        UniqueConstraint(
            "automation_rule_id",
            "source_post_key",
            name="uq_automation_execution_rule_source",
        ),
        Index("ix_automation_executions_user_created", "user_id", "created_at"),
        Index("ix_automation_executions_status_created", "status", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    automation_rule_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automation_rules.id", ondelete="RESTRICT"), nullable=False
    )
    source_message_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("telegram_messages.id", ondelete="SET NULL"), nullable=True
    )
    source_post_key: Mapped[str] = mapped_column(String(800), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    matched_conditions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    automation_rule: Mapped[AutomationRule] = relationship()


class PublishingJob(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "publishing_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'SCHEDULED', 'AWAITING_APPROVAL', 'PROCESSING', "
            "'UPLOADING', 'PUBLISHED', 'FAILED', 'RETRYING', 'CANCELLED', "
            "'UNSUPPORTED', 'UNKNOWN')",
            name="ck_publishing_jobs_status",
        ),
        UniqueConstraint("idempotency_key", name="uq_publishing_jobs_idempotency_key"),
        UniqueConstraint(
            "automation_rule_id",
            "source_post_key",
            "social_account_id",
            name="uq_publishing_job_rule_source_account",
        ),
        UniqueConstraint(
            "social_account_id",
            "external_post_id",
            name="uq_publishing_job_account_external_post",
        ),
        Index("ix_publishing_jobs_user_status_created", "user_id", "status", "created_at"),
        Index("ix_publishing_jobs_scheduled_at", "scheduled_at"),
        Index("ix_publishing_jobs_claim_expires_at", "claim_expires_at"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_message_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("telegram_messages.id", ondelete="SET NULL"), nullable=True
    )
    source_post_key: Mapped[str] = mapped_column(String(800), nullable=False)
    automation_rule_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automation_rules.id", ondelete="RESTRICT"), nullable=False
    )
    social_account_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(24), nullable=False)
    content_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    external_post_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_post_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    provider_processing_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provider_processing_data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    logs: Mapped[list["PublishingLog"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="PublishingLog.created_at",
    )


class PublishingLog(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "publishing_logs"
    __table_args__ = (
        Index("ix_publishing_logs_job_created", "publishing_job_id", "created_at"),
        Index("ix_publishing_logs_user_created", "user_id", "created_at"),
    )

    publishing_job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("publishing_jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    job: Mapped[PublishingJob] = relationship(back_populates="logs")


class AutomationOutbox(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_outbox"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_automation_outbox_event_key"),
        Index("ix_automation_outbox_available", "processed_at", "available_at", "last_enqueued_at"),
    )

    event_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="TELEGRAM_POST_READY"
    )
    source_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("telegram_sources.id", ondelete="CASCADE"), nullable=True
    )
    message_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("telegram_messages.id", ondelete="CASCADE"), nullable=True
    )
    publishing_job_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("publishing_jobs.id", ondelete="CASCADE"), nullable=True
    )
    media_group_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    event_key: Mapped[str] = mapped_column(String(800), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_enqueued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
