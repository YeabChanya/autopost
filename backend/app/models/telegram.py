import enum
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.auth import User
from app.models.base import Base, TimestampMixin, UUIDMixin


class TelegramBot(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "telegram_bots"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_telegram_bots_user_name"),
        UniqueConstraint("webhook_id", name="uq_telegram_bots_webhook_id"),
    )

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    webhook_secret: Mapped[str] = mapped_column(String(128), nullable=False)
    webhook_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), default=uuid4, nullable=False)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    bot_username: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bot_identity: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    connection_status: Mapped[str] = mapped_column(String(32), default="DISCONNECTED", nullable=False)
    connection_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sources: Mapped[list["TelegramSource"]] = relationship(back_populates="bot", cascade="all, delete-orphan")


class TelegramSourceType(str, enum.Enum):
    CHANNEL = "CHANNEL"
    GROUP = "GROUP"


class TelegramSource(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "telegram_sources"
    __table_args__ = (
        UniqueConstraint("bot_id", "telegram_chat_id", name="uq_telegram_source_bot_chat"),
    )

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    bot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("telegram_bots.id", ondelete="CASCADE"), nullable=False)
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    username: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_type: Mapped[TelegramSourceType] = mapped_column(
        Enum(TelegramSourceType, name="telegram_source_type"), nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    connection_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", nullable=False)
    connection_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    bot: Mapped[TelegramBot] = relationship(back_populates="sources")
    messages: Mapped[list["TelegramMessage"]] = relationship(back_populates="source", cascade="all, delete-orphan")


class TelegramUpdate(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "telegram_updates"
    __table_args__ = (
        UniqueConstraint("bot_id", "telegram_update_id", name="uq_telegram_update_bot_update"),
    )

    bot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("telegram_bots.id", ondelete="CASCADE"), nullable=False)
    telegram_update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    update_type: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class TelegramMessage(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "telegram_messages"
    __table_args__ = (
        UniqueConstraint("source_id", "telegram_message_id", name="uq_telegram_message_source_message"),
    )

    source_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("telegram_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    telegram_update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_type: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_group_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    media_metadata: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    telegram_message_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[TelegramSource] = relationship(back_populates="messages")
    media: Mapped[list["TelegramMedia"]] = relationship(back_populates="message", cascade="all, delete-orphan")


class TelegramMedia(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "telegram_media"
    __table_args__ = (
        UniqueConstraint("message_id", "telegram_file_id", name="uq_telegram_media_message_file"),
    )

    message_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("telegram_messages.id", ondelete="CASCADE"), nullable=False)
    telegram_file_id: Mapped[str] = mapped_column(String(300), nullable=False)
    telegram_file_unique_id: Mapped[str] = mapped_column(String(300), nullable=False)
    file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    object_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    message: Mapped[TelegramMessage] = relationship(back_populates="media")
