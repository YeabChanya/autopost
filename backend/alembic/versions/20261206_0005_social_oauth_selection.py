"""Add secure OAuth selection and account connection metadata.

Revision ID: 20261206_0005
Revises: 20261206_0004
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261206_0005"
down_revision = "20261206_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("social_accounts", "encrypted_access_token", nullable=True)
    op.add_column("social_accounts", sa.Column("token_type", sa.String(32), nullable=True))
    op.add_column(
        "social_accounts",
        sa.Column("scopes", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column("social_accounts", sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("social_accounts", sa.Column("last_validated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("social_accounts", sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("social_accounts", sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("social_accounts", sa.Column("account_type", sa.String(100), nullable=True))
    op.add_column("social_accounts", sa.Column("profile_image_url", sa.String(2000), nullable=True))
    op.execute(
        "UPDATE social_accounts SET connected_at = created_at WHERE connected_at IS NULL"
    )

    op.add_column(
        "social_oauth_states",
        sa.Column("encrypted_code_verifier", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_social_oauth_states_expires_at",
        "social_oauth_states",
        ["expires_at"],
    )

    op.create_table(
        "social_oauth_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("oauth_state_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_account_id", sa.String(300), nullable=False),
        sa.Column("account_name", sa.String(300), nullable=False),
        sa.Column("username", sa.String(300), nullable=True),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("encrypted_refresh_token", sa.Text(), nullable=True),
        sa.Column("token_type", sa.String(32), nullable=True),
        sa.Column("scopes", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("account_type", sa.String(100), nullable=True),
        sa.Column("profile_image_url", sa.String(2000), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.ForeignKeyConstraint(
            ["oauth_state_id"],
            ["social_oauth_states.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "oauth_state_id",
            "external_account_id",
            name="uq_social_oauth_candidate_state_external",
        ),
    )
    op.create_index(
        "ix_social_oauth_candidates_state_id",
        "social_oauth_candidates",
        ["oauth_state_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_social_oauth_candidates_state_id", table_name="social_oauth_candidates")
    op.drop_table("social_oauth_candidates")
    op.drop_index("ix_social_oauth_states_expires_at", table_name="social_oauth_states")
    op.drop_column("social_oauth_states", "encrypted_code_verifier")
    op.drop_column("social_accounts", "profile_image_url")
    op.drop_column("social_accounts", "disconnected_at")
    op.drop_column("social_accounts", "account_type")
    op.drop_column("social_accounts", "last_refreshed_at")
    op.drop_column("social_accounts", "last_validated_at")
    op.drop_column("social_accounts", "connected_at")
    op.drop_column("social_accounts", "scopes")
    op.drop_column("social_accounts", "token_type")
    op.execute(
        "UPDATE social_accounts SET encrypted_access_token = '' "
        "WHERE encrypted_access_token IS NULL"
    )
    op.alter_column("social_accounts", "encrypted_access_token", nullable=False)
