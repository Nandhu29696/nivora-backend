"""Background worker: reminders, weather, Gmail, news, trips and notification delivery.

Run one or more of these alongside the API:  uv run python -m app.worker

Rows are claimed with SELECT ... FOR UPDATE SKIP LOCKED, so several workers never pick the
same reminder, and a reminder creates at most one notification (unique reminder_id).
Delivery is at-least-once: if the process dies after sending but before committing, that
notification can be sent again.
"""

import asyncio
import signal
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant.brief import briefs_due
from app.assistant.rules import rules_due
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.logging import configure_logging, log
from app.email_agent.service import sync_due
from app.models import Notification, Reminder
from app.models.base import utcnow
from app.news.service import digests_due, refresh_job
from app.notifications.service import deliver, notify_for_reminder
from app.travel.service import check_trips
from app.weather.service import check_due_places

BATCH = 50


async def fire_due_reminders(db: AsyncSession, now: datetime) -> int:
    reminders = (await db.scalars(
        select(Reminder)
        .where(Reminder.status == "scheduled", Reminder.remind_at <= now)
        .order_by(Reminder.remind_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )).all()
    for reminder in reminders:
        await notify_for_reminder(db, reminder, now)
        reminder.status = "sent"
        reminder.sent_at = now
    await db.commit()
    return len(reminders)


async def deliver_due_notifications(db: AsyncSession, now: datetime) -> int:
    pending = (await db.scalars(
        select(Notification)
        .where(Notification.status == "pending", Notification.deliver_after <= now)
        .order_by(Notification.deliver_after)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )).all()
    for n in pending:
        await deliver(db, n, now)
    await db.commit()
    return len(pending)


async def _job(name: str, fn: Callable[[AsyncSession, datetime], Awaitable[int]]) -> int:
    """Run one job in its own session; a failure is logged and doesn't stop the others."""
    try:
        async with SessionLocal() as db:
            return await fn(db, utcnow())
    except Exception:  # noqa: BLE001
        log.exception("worker_job_failed", job=name)
        return 0


async def tick() -> dict[str, int]:
    # Order matters: anything that creates notifications runs before delivery.
    return {
        "reminders_fired": await _job("reminders", fire_due_reminders),
        "weather_alerts": await _job("weather", check_due_places),
        "emails_synced": await _job("gmail", sync_due),
        "news_stories_updated": await _job("news_refresh", refresh_job),
        "news_digests": await _job("news_digest", digests_due),
        "travel_alerts": await _job("travel", check_trips),
        "rules_fired": await _job("rules", rules_due),
        "briefs_sent": await _job("brief", briefs_due),
        "notifications_processed": await _job("deliver", deliver_due_notifications),
    }


async def main() -> None:
    configure_logging()
    get_settings().require_safe()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows: Ctrl+C raises KeyboardInterrupt instead
            pass
    poll = get_settings().worker_poll_seconds
    log.info("worker_started", poll_seconds=poll)
    while not stop.is_set():
        counts = await tick()
        if any(counts.values()):
            log.info("worker_tick", **counts)
        try:
            await asyncio.wait_for(stop.wait(), timeout=poll)
        except TimeoutError:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
