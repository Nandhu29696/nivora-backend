import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.specialists import TaskAgent
from app.api.deps import CurrentUser, get_current_user
from app.core.database import get_db
from app.integrations import connections as integrations
from app.models.base import utcnow
from app.schemas.phase1 import (
    AgendaOut,
    ApprovalOut,
    CalendarEventOut,
    ReminderOut,
    RemindRequest,
    TaskCreate,
    TaskOut,
    TaskSummary,
    TaskUpdate,
)
from app.services import approvals as approval_service
from app.services import tasks as task_service
from app.services.timeutil import day_bounds, user_zone

router = APIRouter(tags=["tasks"])
_task_agent = TaskAgent()


async def _task_or_404(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID):  # type: ignore[no-untyped-def]
    task = await task_service.get_task(db, user_id, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    view: task_service.View = Query("today"),
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TaskOut]:
    tasks = await task_service.list_tasks(db, current.user.id, view)
    return [TaskOut.model_validate(t) for t in tasks]


@router.get("/tasks/summary", response_model=TaskSummary)
async def task_summary(
    current: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> TaskSummary:
    return TaskSummary(**await task_service.summary(db, current.user.id))


@router.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreate,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskOut:
    # The user typing a task is their own action, so it needs no approval.
    task = await task_service.create_task(db, current.user.id, **body.model_dump())
    return TaskOut.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskOut:
    task = await _task_or_404(db, current.user.id, task_id)
    changes = body.model_dump(exclude_unset=True)
    done = changes.pop("done", None)
    for field, value in changes.items():
        setattr(task, field, value)
    if done is not None:
        await task_service.set_done(db, task, done)
    else:
        await db.commit()
    return TaskOut.model_validate(task)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: uuid.UUID,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    task = await _task_or_404(db, current.user.id, task_id)
    await db.delete(task)
    await db.commit()


@router.post("/tasks/{task_id}/remind", response_model=ApprovalOut,
             status_code=status.HTTP_201_CREATED)
async def propose_reminder(
    task_id: uuid.UUID,
    body: RemindRequest,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApprovalOut:
    """The Task Agent proposes a reminder. It only runs after the user approves it (L2)."""
    task = await _task_or_404(db, current.user.id, task_id)
    action = _task_agent.propose_reminder(task, body.remind_at)
    try:
        approval = await approval_service.create_proposal(db, current.user.id, "task", action)
    except approval_service.ApprovalError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return ApprovalOut.model_validate(approval)


@router.get("/reminders", response_model=list[ReminderOut])
async def list_reminders(
    current: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[ReminderOut]:
    return [ReminderOut.model_validate(r)
            for r in await task_service.upcoming_reminders(db, current.user.id)]


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_reminder(
    reminder_id: uuid.UUID,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    if not await task_service.cancel_reminder(db, current.user.id, reminder_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No scheduled reminder to cancel")


@router.get("/agenda", response_model=AgendaOut)
async def agenda(
    current: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AgendaOut:
    """Today's schedule: tasks, reminders and (if connected) Google Calendar events.

    Events are read live from Google and not stored. If Google fails, the rest still loads.
    """
    tz = await user_zone(db, current.user.id)
    now = utcnow()
    overdue = await task_service.list_tasks(db, current.user.id, "overdue")
    today = await task_service.list_tasks(db, current.user.id, "today")
    reminders = await task_service.upcoming_reminders(db, current.user.id, limit=10)
    start, end = day_bounds(now, tz)
    calendar_status, events = await integrations.todays_events(db, current.user.id, start, end)
    return AgendaOut(
        date=now.astimezone(tz).date().isoformat(),
        timezone=str(tz),
        overdue=[TaskOut.model_validate(t) for t in overdue],
        today=[TaskOut.model_validate(t) for t in today],
        reminders=[ReminderOut.model_validate(r) for r in reminders],
        calendar_status=calendar_status,
        events=[CalendarEventOut(**vars(e)) for e in events],
    )
