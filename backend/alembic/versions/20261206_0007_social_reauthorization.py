"""Bind reauthorization transactions to the existing owned account.

Revision ID: 20261206_0007
Revises: 20261206_0006
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261206_0007"
down_revision = "20261206_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "reconnect_account_id" not in {
        column["name"] for column in inspector.get_columns("social_oauth_states")
    }:
        op.add_column(
            "social_oauth_states",
            sa.Column("reconnect_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
    if "fk_social_oauth_state_reconnect_account" not in {
        constraint["name"] for constraint in inspector.get_foreign_keys("social_oauth_states")
    }:
        op.create_foreign_key(
            "fk_social_oauth_state_reconnect_account",
            "social_oauth_states",
            "social_accounts",
            ["reconnect_account_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.execute(
        "UPDATE social_accounts SET connected_at = created_at WHERE connected_at IS NULL"
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_social_oauth_state_reconnect_account",
        "social_oauth_states",
        type_="foreignkey",
    )
    op.drop_column("social_oauth_states", "reconnect_account_id")
