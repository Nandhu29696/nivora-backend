"""What the agents spend: model calls (tokens) and calls to outside services.

No content is stored: no prompts, replies, URLs with ids or e-mail addresses. Only which
agent, which service or model, how many tokens, how long it took and whether it worked.
"""

import uuid
from datetime import datetime

from sqlalchemy import Float, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class ApiUsage(Base):
    __tablename__ = "api_usage"
    __table_args__ = (
        Index("ix_api_usage_occurred_at", "occurred_at"),
        Index("ix_api_usage_agent_occurred", "agent", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    occurred_at: Mapped[datetime] = mapped_column(default=utcnow)
    agent: Mapped[str] = mapped_column(String(32))  # task, email, … assistant, system
    service: Mapped[str] = mapped_column(String(32))  # llm, open_meteo, gmail, …
    operation: Mapped[str] = mapped_column(String(120), default="")  # host or model profile
    model: Mapped[str | None] = mapped_column(String(120))
    ok: Mapped[bool] = mapped_column(default=True)
    http_status: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)


class LlmPrice(Base):
    """US dollars per million tokens, set by an admin. Costs are estimated with these."""

    __tablename__ = "llm_prices"

    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    input_per_million: Mapped[float] = mapped_column(Float, default=0.0)
    output_per_million: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
