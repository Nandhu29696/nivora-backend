"""Persist worker and request operations telemetry.

Revision ID: 0011
Revises: 0010
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_runs", sa.Column("last_started_at", sa.DateTime(timezone=True)))
    op.add_column("job_runs", sa.Column("last_completed_at", sa.DateTime(timezone=True)))
    op.add_column("job_runs", sa.Column("last_duration_ms", sa.Integer()))
    op.add_column("job_runs", sa.Column("last_status", sa.String(length=16)))
    op.add_column("job_runs", sa.Column("last_result_count", sa.Integer()))
    op.add_column("job_runs", sa.Column("last_error_type", sa.String(length=100)))

    op.create_table(
        "job_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
                  nullable=False),
        sa.Column("job_name", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False),
        sa.Column("error_type", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_executions")),
    )
    op.create_index("ix_job_executions_job_started", "job_executions", ["job_name", "started_at"])
    op.create_index("ix_job_executions_started_at", "job_executions", ["started_at"])

    op.create_table(
        "worker_heartbeats",
        sa.Column("worker_id", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("poll_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("worker_id", name=op.f("pk_worker_heartbeats")),
    )

    op.create_table(
        "request_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
                  nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_request_logs")),
    )
    op.create_index("ix_request_logs_request_id", "request_logs", ["request_id"])
    op.create_index("ix_request_logs_occurred_at", "request_logs", ["occurred_at"])
    op.create_index(
        "ix_request_logs_status_occurred", "request_logs", ["status_code", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_request_logs_status_occurred", table_name="request_logs")
    op.drop_index("ix_request_logs_occurred_at", table_name="request_logs")
    op.drop_index("ix_request_logs_request_id", table_name="request_logs")
    op.drop_table("request_logs")
    op.drop_table("worker_heartbeats")
    op.drop_index("ix_job_executions_started_at", table_name="job_executions")
    op.drop_index("ix_job_executions_job_started", table_name="job_executions")
    op.drop_table("job_executions")
    op.drop_column("job_runs", "last_error_type")
    op.drop_column("job_runs", "last_result_count")
    op.drop_column("job_runs", "last_status")
    op.drop_column("job_runs", "last_duration_ms")
    op.drop_column("job_runs", "last_completed_at")
    op.drop_column("job_runs", "last_started_at")
