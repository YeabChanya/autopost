"""Track provider refresh-token expiration separately.

Revision ID: 20261206_0006
Revises: 20261206_0005
"""

from alembic import op
import sqlalchemy as sa

revision = "20261206_0006"
down_revision = "20261206_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "social_accounts",
        sa.Column("refresh_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "social_oauth_candidates",
        sa.Column("refresh_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE social_accounts "
        "SET refresh_token_expires_at = token_expires_at, token_expires_at = NULL "
        "WHERE platform IN ('FACEBOOK', 'INSTAGRAM')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE social_accounts "
        "SET token_expires_at = refresh_token_expires_at "
        "WHERE platform IN ('FACEBOOK', 'INSTAGRAM') AND token_expires_at IS NULL"
    )
    op.drop_column("social_oauth_candidates", "refresh_token_expires_at")
    op.drop_column("social_accounts", "refresh_token_expires_at")
