"""Add Telegram integration models.

Revision ID: 20261205_0003
Revises: 20261205_0002
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261205_0003"
down_revision = "20261205_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source_type = postgresql.ENUM("CHANNEL", "GROUP", name="telegram_source_type", create_type=False)
    source_type.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "telegram_bots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("encrypted_token", sa.Text(), nullable=False),
        sa.Column("webhook_secret", sa.String(128), nullable=False),
        sa.Column("webhook_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("webhook_url", sa.String(500), nullable=True),
        sa.Column("bot_username", sa.String(200), nullable=True),
        sa.Column("bot_identity", postgresql.JSONB(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("connection_status", sa.String(32), nullable=False, server_default="DISCONNECTED"),
        sa.Column("connection_error", sa.Text(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_telegram_bots_user_name"),
        sa.UniqueConstraint("webhook_id", name="uq_telegram_bots_webhook_id"),
    )
    op.create_index("ix_telegram_bots_user_id", "telegram_bots", ["user_id"])

    op.create_table(
        "telegram_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("username", sa.String(200), nullable=True),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("connection_status", sa.String(32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("connection_error", sa.Text(), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["bot_id"], ["telegram_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "telegram_chat_id", name="uq_telegram_source_bot_chat"),
    )
    op.create_index("ix_telegram_sources_user_id", "telegram_sources", ["user_id"])

    op.create_table(
        "telegram_updates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("bot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("telegram_update_id", sa.BigInteger(), nullable=False),
        sa.Column("update_type", sa.String(64), nullable=False),
        sa.Column("processing_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["bot_id"], ["telegram_bots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "telegram_update_id", name="uq_telegram_update_bot_update"),
    )

    op.create_table(
        "telegram_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_update_id", sa.BigInteger(), nullable=False),
        sa.Column("message_type", sa.String(32), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("media_group_id", sa.String(200), nullable=True),
        sa.Column("media_metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("telegram_message_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["source_id"], ["telegram_sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "telegram_message_id", name="uq_telegram_message_source_message"),
    )
    op.create_index("ix_telegram_messages_source_id", "telegram_messages", ["source_id"])

    op.create_table(
        "telegram_media",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("telegram_file_id", sa.String(300), nullable=False),
        sa.Column("telegram_file_unique_id", sa.String(300), nullable=False),
        sa.Column("file_name", sa.String(500), nullable=True),
        sa.Column("mime_type", sa.String(200), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("object_key", sa.String(1000), nullable=True),
        sa.Column("processing_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["message_id"], ["telegram_messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", "telegram_file_id", name="uq_telegram_media_message_file"),
    )


def downgrade() -> None:
    op.drop_table("telegram_media")
    op.drop_index("ix_telegram_messages_source_id", table_name="telegram_messages")
    op.drop_table("telegram_messages")
    op.drop_table("telegram_updates")
    op.drop_index("ix_telegram_sources_user_id", table_name="telegram_sources")
    op.drop_table("telegram_sources")
    op.drop_index("ix_telegram_bots_user_id", table_name="telegram_bots")
    op.drop_table("telegram_bots")
    postgresql.ENUM(name="telegram_source_type").drop(op.get_bind(), checkfirst=True)
