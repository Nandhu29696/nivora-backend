import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Trip(Base):
    """A trip the user is planning. Personal AI Agent plans and estimates; it never books or
    pays."""

    __tablename__ = "trips"
    __table_args__ = (Index("ix_trips_owner_start", "owner_user_id", "start_date"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"))
    destination: Mapped[str] = mapped_column(String(200))  # "Lisbon, Lisbon, Portugal"
    country_code: Mapped[str | None] = mapped_column(String(2))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    travellers: Mapped[int] = mapped_column(Integer, default=1)
    budget_style: Mapped[str] = mapped_column(String(16), default="mid")  # budget|mid|comfort
    interests: Mapped[list[str]] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    flights_booked: Mapped[bool] = mapped_column(Boolean, default=False)
    stay_booked: Mapped[bool] = mapped_column(Boolean, default=False)
    # [{"date": "2026-12-17", "title": "...", "morning": "...", "afternoon": "...",
    #   "evening": "..."}]
    itinerary: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    itinerary_generated_by: Mapped[str] = mapped_column(String(16), default="template")
    packing_approval_id: Mapped[uuid.UUID | None]
    # Keys of reminders and warnings already sent, e.g. "week_before", "weather:2026-12-18"
    alerts_sent: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
