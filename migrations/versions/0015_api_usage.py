"""Agent usage: model tokens and outside-service calls, and model prices for cost estimates.

Revision ID: 0015
Revises: 0014
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "api_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
                  nullable=False),
        sa.Column("occurred_at", TS, nullable=False),
        sa.Column("agent", sa.String(32), nullable=False),
        sa.Column("service", sa.String(32), nullable=False),
        sa.Column("operation", sa.String(120), nullable=False),
        sa.Column("model", sa.String(120)),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_api_usage_occurred_at", "api_usage", ["occurred_at"])
    op.create_index("ix_api_usage_agent_occurred", "api_usage", ["agent", "occurred_at"])
    op.create_table(
        "llm_prices",
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("input_per_million", sa.Float(), nullable=False),
        sa.Column("output_per_million", sa.Float(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("model"),
    )


def downgrade() -> None:
    op.drop_table("llm_prices")
    op.drop_index("ix_api_usage_agent_occurred", table_name="api_usage")
    op.drop_index("ix_api_usage_occurred_at", table_name="api_usage")
    op.drop_table("api_usage")
