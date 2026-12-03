"""Health & Wellness Agent: profile, logs, medicines, doses and appointments.

Revision ID: 0013
Revises: 0012
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def _id() -> sa.Column:
    return sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False)


def _owner() -> sa.Column:
    return sa.Column("owner_user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        "health_profiles",
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("consented_at", TS),
        sa.Column("water_goal_ml", sa.Integer(), nullable=False),
        sa.Column("sleep_goal_min", sa.Integer(), nullable=False),
        sa.Column("exercise_goal_min", sa.Integer(), nullable=False),
        sa.Column("include_in_brief", sa.Boolean(), nullable=False),
        sa.Column("ai_tips", sa.Boolean(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "health_logs",
        _id(), _owner(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("logged_at", TS, nullable=False),
        sa.Column("amount", sa.Float()),
        sa.Column("meal_slot", sa.String(16)),
        sa.Column("note_enc", sa.Text()),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(24), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_health_logs_owner_logged_at", "health_logs",
                    ["owner_user_id", "logged_at"])
    op.create_table(
        "medications",
        _id(), _owner(),
        sa.Column("name_enc", sa.Text(), nullable=False),
        sa.Column("dose_enc", sa.Text()),
        sa.Column("times", postgresql.JSONB(), nullable=False),
        sa.Column("weekdays", postgresql.JSONB(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("pills_left", sa.Integer()),
        sa.Column("refill_at", sa.Integer()),
        sa.Column("refill_warned", sa.Boolean(), nullable=False),
        sa.Column("missed_alert", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_medications_owner_user_id", "medications", ["owner_user_id"])
    op.create_table(
        "medication_doses",
        _id(), _owner(),
        sa.Column("medication_id", UUID, sa.ForeignKey("medications.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("scheduled_at", TS, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("taken_at", TS),
        sa.Column("reminded_at", TS),
        sa.Column("followed_up_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("medication_id", "scheduled_at", name="uq_medication_doses_slot"),
    )
    op.create_index("ix_medication_doses_owner_user_id", "medication_doses", ["owner_user_id"])
    op.create_index("ix_medication_doses_medication_id", "medication_doses", ["medication_id"])
    op.create_index("ix_medication_doses_status_scheduled", "medication_doses",
                    ["status", "scheduled_at"])
    op.create_table(
        "appointments",
        _id(), _owner(),
        sa.Column("title_enc", sa.Text(), nullable=False),
        sa.Column("place_enc", sa.Text()),
        sa.Column("notes_enc", sa.Text()),
        sa.Column("starts_at", TS, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("day_before_sent", sa.Boolean(), nullable=False),
        sa.Column("hour_before_sent", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_appointments_owner_user_id", "appointments", ["owner_user_id"])


def downgrade() -> None:
    op.drop_table("appointments")
    op.drop_table("medication_doses")
    op.drop_table("medications")
    op.drop_table("health_logs")
    op.drop_table("health_profiles")
