"""Store verified Google account email for each connection.

Revision ID: 0010
Revises: 0009
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("connections", sa.Column("connected_email", sa.String(320), nullable=True))


def downgrade() -> None:
    op.drop_column("connections", "connected_email")
