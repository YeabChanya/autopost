"""Add last login tracking.

Revision ID: 20261205_0002
Revises: 20261205_0001
"""

from alembic import op
import sqlalchemy as sa

revision = "20261205_0002"
down_revision = "20261205_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_login_at")
