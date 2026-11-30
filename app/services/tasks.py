"""Task queries and changes. Every query is scoped to the owner."""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Reminder, Task
from app.models.base import utcnow
from app.services.timeutil import day_bounds, user_zone

View = Literal["today", "overdue", "upcoming", "someday", "done", "all"]


async def _bounds(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> tuple[datetime, datetime]:
    return day_bounds(now, await user_zone(db, user_id))


def _view_query(user_id: uuid.UUID, view: View, start: datetime, end: datetime) -> Select:
    q = select(Task).where(Task.owner_user_id == user_id)
    match view:
        case "overdue":
            q = q.where(Task.status == "open", Task.due_at < start)
        case "today":
            q = q.where(Task.due_at >= start, Task.due_at < end)
        case "upcoming":
            q = q.where(Task.status == "open", Task.due_at >= end)
        case "someday":
            q = q.where(Task.status == "open", Task.due_at.is_(None))
        case "done":
            q = q.where(Task.status == "done")
    order = Task.completed_at.desc() if view == "done" else Task.due_at.asc().nulls_last()
    return q.order_by(order, Task.created_at)


async def list_tasks(db: AsyncSession, user_id: uuid.UUID, view: View) -> list[Task]:
    start, end = await _bounds(db, user_id, utcnow())
    return list((await db.scalars(_view_query(user_id, view, start, end).limit(200))).all())


async def summary(db: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    start, end = await _bounds(db, user_id, utcnow())
    counts: dict[str, int] = {}
    for view in ("overdue", "upcoming", "someday"):
        q = _view_query(user_id, view, start, end).order_by(None)
        counts[view] = await db.scalar(select(func.count()).select_from(q.subquery())) or 0
    today = (await db.execute(
        select(Task.status, func.count()).where(
            Task.owner_user_id == user_id, Task.due_at >= start, Task.due_at < end
        ).group_by(Task.status)
    )).all()
    by_status = {status: n for status, n in today}
    counts["today_open"] = by_status.get("open", 0)
    counts["today_done"] = by_status.get("done", 0)
    return counts


async def get_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task | None:
    task = await db.get(Task, task_id)
    return task if task and task.owner_user_id == user_id else None


async def create_task(db: AsyncSession, user_id: uuid.UUID, **fields: object) -> Task:
    task = Task(owner_user_id=user_id, **fields)
    db.add(task)
    await db.commit()
    return task


async def set_done(db: AsyncSession, task: Task, done: bool) -> Task:
    task.status = "done" if done else "open"
    task.completed_at = utcnow() if done else None
    if done:
        # A finished task needs no more reminders.
        await db.execute(
            update(Reminder)
            .where(Reminder.task_id == task.id, Reminder.status == "scheduled")
            .values(status="cancelled")
        )
    db.add(AuditLog(owner_user_id=task.owner_user_id, actor="user",
                    action="task.completed" if done else "task.reopened", target=str(task.id)))
    await db.commit()
    return task


async def upcoming_reminders(
    db: AsyncSession, user_id: uuid.UUID, limit: int = 20
) -> list[Reminder]:
    q = (select(Reminder)
         .where(Reminder.owner_user_id == user_id, Reminder.status == "scheduled")
         .order_by(Reminder.remind_at).limit(limit))
    return list((await db.scalars(q)).all())


async def cancel_reminder(db: AsyncSession, user_id: uuid.UUID, reminder_id: uuid.UUID) -> bool:
    """Undo for an approved reminder, as long as it hasn't fired."""
    reminder = await db.get(Reminder, reminder_id)
    if reminder is None or reminder.owner_user_id != user_id or reminder.status != "scheduled":
        return False
    reminder.status = "cancelled"
    db.add(AuditLog(owner_user_id=user_id, actor="user", action="reminder.cancelled",
                    target=str(reminder.id)))
    await db.commit()
    return True
