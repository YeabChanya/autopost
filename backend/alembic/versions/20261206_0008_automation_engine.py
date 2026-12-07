"""Create automation rules, execution records, jobs, and a transactional outbox.

Revision ID: 20261206_0008
Revises: 20261206_0007
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261206_0008"
down_revision = "20261206_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "automation_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("trigger_type", sa.String(40), nullable=False, server_default="NEW_TELEGRAM_POST"),
        sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("publishing_delay_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("automatic_publishing", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_automation_rules_user_active_priority",
        "automation_rules",
        ["user_id", "is_active", "priority"],
    )

    op.create_table(
        "automation_destinations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("automation_rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("social_account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("caption_mode", sa.String(32), nullable=False, server_default="ORIGINAL"),
        sa.Column("caption_template", sa.Text(), nullable=True),
        sa.Column("caption_prefix", sa.Text(), nullable=True),
        sa.Column("caption_suffix", sa.Text(), nullable=True),
        sa.Column("hashtags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("hashtag_mode", sa.String(16), nullable=False, server_default="APPEND"),
        sa.ForeignKeyConstraint(["automation_rule_id"], ["automation_rules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["social_account_id"], ["social_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "automation_rule_id",
            "social_account_id",
            name="uq_automation_destination_rule_account",
        ),
    )
    op.create_index(
        "ix_automation_destinations_rule_enabled",
        "automation_destinations",
        ["automation_rule_id", "is_enabled"],
    )

    op.create_table(
        "automation_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("automation_rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_post_key", sa.String(800), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("matched_conditions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["automation_rule_id"], ["automation_rules.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_message_id"], ["telegram_messages.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "automation_rule_id",
            "source_post_key",
            name="uq_automation_execution_rule_source",
        ),
    )
    op.create_index(
        "ix_automation_executions_user_created",
        "automation_executions",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_automation_executions_status_created",
        "automation_executions",
        ["status", "created_at"],
    )

    op.create_table(
        "publishing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_post_key", sa.String(800), nullable=False),
        sa.Column("automation_rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("social_account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("content_payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_message_id"], ["telegram_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["automation_rule_id"], ["automation_rules.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["social_account_id"], ["social_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_publishing_jobs_idempotency_key"),
        sa.UniqueConstraint(
            "automation_rule_id",
            "source_post_key",
            "social_account_id",
            name="uq_publishing_job_rule_source_account",
        ),
    )
    op.create_index(
        "ix_publishing_jobs_user_status_created",
        "publishing_jobs",
        ["user_id", "status", "created_at"],
    )
    op.create_index("ix_publishing_jobs_scheduled_at", "publishing_jobs", ["scheduled_at"])

    op.create_table(
        "automation_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False, server_default="TELEGRAM_POST_READY"),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("publishing_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("media_group_id", sa.String(200), nullable=True),
        sa.Column("event_key", sa.String(800), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_enqueued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["source_id"], ["telegram_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["telegram_messages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["publishing_job_id"], ["publishing_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_key", name="uq_automation_outbox_event_key"),
    )
    op.create_index(
        "ix_automation_outbox_available",
        "automation_outbox",
        ["processed_at", "available_at", "last_enqueued_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_automation_outbox_available", table_name="automation_outbox")
    op.drop_table("automation_outbox")
    op.drop_index("ix_publishing_jobs_scheduled_at", table_name="publishing_jobs")
    op.drop_index("ix_publishing_jobs_user_status_created", table_name="publishing_jobs")
    op.drop_table("publishing_jobs")
    op.drop_index("ix_automation_executions_status_created", table_name="automation_executions")
    op.drop_index("ix_automation_executions_user_created", table_name="automation_executions")
    op.drop_table("automation_executions")
    op.drop_index(
        "ix_automation_destinations_rule_enabled",
        table_name="automation_destinations",
    )
    op.drop_table("automation_destinations")
    op.drop_index("ix_automation_rules_user_active_priority", table_name="automation_rules")
    op.drop_table("automation_rules")
