"""Health H3/H4: AI tip cache, steps goal, weekly report marker, phone sync.

Revision ID: 0014
Revises: 0013
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("health_profiles", sa.Column("ai_tips_cache", postgresql.JSONB()))
    op.add_column("health_profiles", sa.Column("steps_goal", sa.Integer(), nullable=False,
                                               server_default="8000"))
    op.add_column("health_profiles", sa.Column("last_report_week", sa.String(10)))
    op.add_column("health_profiles", sa.Column("sync_source", sa.String(24)))
    op.add_column("health_profiles",
                  sa.Column("last_synced_at", sa.DateTime(timezone=True)))
    op.add_column("health_logs", sa.Column("external_id", sa.String(160)))
    op.create_unique_constraint("uq_health_logs_external", "health_logs",
                                ["owner_user_id", "source", "external_id"])


def downgrade() -> None:
    op.drop_constraint("uq_health_logs_external", "health_logs", type_="unique")
    op.drop_column("health_logs", "external_id")
    for col in ("last_synced_at", "sync_source", "last_report_week", "steps_goal",
                "ai_tips_cache"):
        op.drop_column("health_profiles", col)
