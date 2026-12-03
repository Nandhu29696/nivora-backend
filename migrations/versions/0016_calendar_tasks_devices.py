"""Calendar events copied into tasks, and the watches and apps that health data came from.

Revision ID: 0016
Revises: 0015
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("tasks", sa.Column("external_source", sa.String(24)))
    op.add_column("tasks", sa.Column("external_id", sa.String(200)))
    op.add_column("tasks", sa.Column("ends_at", TS))
    op.add_column("tasks", sa.Column("location", sa.String(300)))
    op.create_unique_constraint("uq_tasks_external", "tasks",
                                ["owner_user_id", "external_source", "external_id"])
    op.add_column("connections", sa.Column("sync_to_tasks", sa.Boolean(),
                                           server_default=sa.true(), nullable=False))
    op.add_column("connections", sa.Column("synced_at", TS))
    op.add_column("health_profiles", sa.Column("sync_origins", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("health_profiles", "sync_origins")
    op.drop_column("connections", "synced_at")
    op.drop_column("connections", "sync_to_tasks")
    op.drop_constraint("uq_tasks_external", "tasks", type_="unique")
    op.drop_column("tasks", "location")
    op.drop_column("tasks", "ends_at")
    op.drop_column("tasks", "external_id")
    op.drop_column("tasks", "external_source")
