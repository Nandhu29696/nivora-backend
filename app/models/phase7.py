import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import Boolean, Date, ForeignKey, String, Time, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow

BRIEF_SECTIONS = ["tasks", "weather", "email", "news", "travel"]


class AssistantSettings(Base):
    """Per-user settings for the morning brief. No row means the defaults."""

    __tablename__ = "assistant_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    brief_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    brief_time: Mapped[time] = mapped_column(Time, default=time(7, 0))
    brief_sections: Mapped[list[str]] = mapped_column(JSONB, default=lambda: list(BRIEF_SECTIONS))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class DailyBrief(Base):
    """The brief sent on one local day. Unique per day, so it goes out once."""

    __tablename__ = "daily_briefs"
    __table_args__ = (UniqueConstraint("user_id", "brief_date"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    brief_date: Mapped[date] = mapped_column(Date)
    headline: Mapped[str] = mapped_column(String(300))
    # [{"key": "tasks", "agent": "task", "title": "Tasks", "lines": ["..."]}]
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class StandingRule(Base):
    """A rule the user set up, e.g. "every Friday at 17:00 remind me…". Rules only notify."""

    __tablename__ = "standing_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # reminder | weather | email
    label: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Dedupe: the local date (or other key) it last fired for.
    last_fired_key: Mapped[str | None] = mapped_column(String(64))
    # Kind-specific progress, e.g. {"last_seen": "<iso time>"} for email rules.
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
