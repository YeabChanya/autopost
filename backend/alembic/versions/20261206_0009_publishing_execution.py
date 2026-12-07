"""Add publishing execution state, provider references, and event history.

Revision ID: 20261206_0009
Revises: 20261206_0008
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261206_0009"
down_revision = "20261206_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "publishing_jobs",
        sa.Column("error_code", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.alter_column("publishing_jobs", "attempt_count", server_default=None)
    op.add_column(
        "publishing_jobs",
        sa.Column("external_post_id", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column("external_post_url", sa.String(length=2000), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column("provider_processing_id", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column(
            "provider_processing_data",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.alter_column("publishing_jobs", "provider_processing_data", server_default=None)
    op.add_column(
        "publishing_jobs",
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "publishing_jobs",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_publishing_jobs_status",
        "publishing_jobs",
        "status IN ('PENDING', 'SCHEDULED', 'AWAITING_APPROVAL', 'PROCESSING', "
        "'UPLOADING', 'PUBLISHED', 'FAILED', 'RETRYING', 'CANCELLED', "
        "'UNSUPPORTED', 'UNKNOWN')",
    )
    op.create_unique_constraint(
        "uq_publishing_job_account_external_post",
        "publishing_jobs",
        ["social_account_id", "external_post_id"],
    )
    op.create_index(
        "ix_publishing_jobs_claim_expires_at",
        "publishing_jobs",
        ["claim_expires_at"],
    )

    op.create_table(
        "publishing_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("publishing_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["publishing_job_id"], ["publishing_jobs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_publishing_logs_job_created",
        "publishing_logs",
        ["publishing_job_id", "created_at"],
    )
    op.create_index(
        "ix_publishing_logs_user_created",
        "publishing_logs",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_publishing_logs_user_created", table_name="publishing_logs")
    op.drop_index("ix_publishing_logs_job_created", table_name="publishing_logs")
    op.drop_table("publishing_logs")
    op.drop_index("ix_publishing_jobs_claim_expires_at", table_name="publishing_jobs")
    op.drop_constraint(
        "uq_publishing_job_account_external_post",
        "publishing_jobs",
        type_="unique",
    )
    op.drop_constraint("ck_publishing_jobs_status", "publishing_jobs", type_="check")
    op.drop_column("publishing_jobs", "published_at")
    op.drop_column("publishing_jobs", "started_at")
    op.drop_column("publishing_jobs", "claim_expires_at")
    op.drop_column("publishing_jobs", "provider_processing_data")
    op.drop_column("publishing_jobs", "provider_processing_id")
    op.drop_column("publishing_jobs", "external_post_url")
    op.drop_column("publishing_jobs", "external_post_id")
    op.drop_column("publishing_jobs", "attempt_count")
    op.drop_column("publishing_jobs", "error_code")
