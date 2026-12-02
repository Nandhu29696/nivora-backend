"""Sample data for trying out the dashboard and the admin panel.

    uv run python -m app.seed load      # add sample users, activity and data for every admin
    uv run python -m app.seed reset     # remove everything `load` added
    uv run python -m app.seed reload    # reset, then load again with fresh dates

What it adds:
- 14 sample people at example.com (two admins, two disabled), with 30 days of history.
  They can't sign in: their only sign-in method is a made-up Google identity.
- Audit activity for everyone: sign-ins, sign-ups, role changes, approvals, lockouts.
- For each real admin account: tasks (overdue, today, upcoming, done), approvals waiting
  and decided, alerts, a reminder and an upcoming trip, so every dashboard card has data.

Only the rows it created are removed by `reset` (their ids are kept in one audit-log entry).
It refuses to run when APP_ENV is production.
"""

import argparse
import asyncio
import random
import sys
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.auth import roles
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import (
    Approval,
    AuditLog,
    Notification,
    OAuthIdentity,
    Profile,
    Reminder,
    Role,
    Task,
    Trip,
    User,
    UserRole,
)
from app.models.base import utcnow
from app.services.approvals import hash_payload

MANIFEST_ACTION = "seed.loaded"
DOMAIN = "example.com"
SAMPLE = {"sample": True}  # on every audit entry this adds, so `reset` finds them

# name, role, status, days since joining
PEOPLE: list[tuple[str, str, str, int]] = [
    ("Priya Shah", "user", "active", 29),
    ("Sam Carter", "admin", "active", 27),
    ("Jordan Lee", "user", "disabled", 25),
    ("Maria Lopez", "user", "active", 0),
    ("Alex Morgan", "user", "active", 1),
    ("Chen Wei", "user", "active", 21),
    ("Fatima Noor", "user", "active", 18),
    ("Lucas Silva", "user", "active", 15),
    ("Emma Brown", "admin", "active", 12),
    ("Noah Kim", "user", "active", 9),
    ("Olivia Rossi", "user", "disabled", 7),
    ("Arjun Rao", "user", "active", 5),
    ("Grace Okafor", "user", "active", 3),
    ("Tom Fischer", "user", "active", 2),
]
AGENTS = ["task", "notification", "weather", "email", "news", "travel"]


def _email(name: str) -> str:
    return f"{name.lower().replace(' ', '.')}@{DOMAIN}"


def _at(now: datetime, days: float, hour: int | None = None, rng: random.Random | None = None
        ) -> datetime:
    when = now - timedelta(days=days)
    if hour is not None:
        minute = rng.randint(0, 59) if rng else 0
        when = when.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when > now:
            when -= timedelta(days=1)
    return when


async def _admins(db) -> list[User]:  # type: ignore[no-untyped-def]
    return list((await db.scalars(
        select(User).join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == roles.ADMIN, User.email.not_in([_email(p[0]) for p in PEOPLE]))
        .order_by(User.created_at))).all())


def _approval(owner: uuid.UUID, agent: str, action: str, summary: str, payload: dict[str, Any],
              created: datetime, status: str = "proposed", decided: datetime | None = None
              ) -> Approval:
    return Approval(owner_user_id=owner, agent=agent, action_type=action, level="L2",
                    summary=summary, payload=payload, payload_hash=hash_payload(payload),
                    status=status, created_at=created, decided_at=decided,
                    expires_at=(decided or utcnow()) + timedelta(hours=48))


def _admin_data(owner: User, now: datetime, rng: random.Random) -> list[Any]:
    """A believable week for one admin: what the dashboard and agent screens show."""
    uid = owner.id
    today = now.replace(hour=18, minute=0, second=0, microsecond=0)
    rows: list[Any] = []

    tasks = [
        ("Pay electricity bill", -1, "high", "email", "open"),
        ("Send the design review notes", 0, "high", "user", "open"),
        ("Book a table for Friday", 0, "normal", "user", "open"),
        ("Renew car insurance", 0, "normal", "email", "open"),
        ("Gym", 0, "low", "user", "open"),
        ("Call the bank about the card", 1, "normal", "user", "open"),
        ("Pack an umbrella: rain on Thursday", 2, "low", "weather", "open"),
        ("Check in for the Lisbon flight", 8, "high", "travel", "open"),
        ("Book a Lisbon stay", 3, "high", "travel", "open"),
        ("Read the quarterly report", 5, "low", "news", "open"),
        ("Submit expenses", -2, "normal", "user", "done"),
        ("Reply to the landlord", -1, "normal", "email", "done"),
        ("Order a birthday gift for Mum", -3, "normal", "user", "done"),
    ]
    for title, days, priority, agent, status in tasks:
        due = today + timedelta(days=days)
        rows.append(Task(owner_user_id=uid, title=title, due_at=due, priority=priority,
                         source_agent=agent, status=status,
                         completed_at=due - timedelta(hours=3) if status == "done" else None,
                         created_at=now - timedelta(days=rng.randint(2, 9))))

    rows += [
        _approval(uid, "email", "task.create",
                  "Add a task: reply to Priya about Friday's review",
                  {"title": "Reply to Priya about Friday's review", "priority": "high",
                   "source_agent": "email"}, now - timedelta(minutes=40)),
        _approval(uid, "task", "reminder.create", "Remind you to pay the electricity bill at 18:00",
                  {"title": "Pay electricity bill", "remind_at": today.isoformat()},
                  now - timedelta(hours=2)),
    ]
    for i, (summary, status) in enumerate([
        ("Add a task: renew car insurance", "executed"),
        ("Remind you about the dentist on Monday", "executed"),
        ("Add a task: book a Lisbon stay", "executed"),
        ("Add a task: unsubscribe from a newsletter", "rejected"),
        ("Remind you to water the plants", "executed"),
        ("Add a task: read the quarterly report", "executed"),
    ]):
        created = now - timedelta(days=i + 1, hours=rng.randint(1, 8))
        rows.append(_approval(uid, AGENTS[i % len(AGENTS)], "task.create", summary,
                              {"title": summary.split(": ", 1)[-1], "priority": "normal"},
                              created, status, created + timedelta(minutes=rng.randint(3, 90))))

    alerts = [
        ("task", "Reminder: Pay electricity bill", "Due yesterday at 18:00.", 0.1, "sent"),
        ("weather", "Rain from 15:00", "Take an umbrella this afternoon.", 0.2, "sent"),
        ("email", "4 important emails", "Priya Shah, your bank and 2 more.", 0.3, "sent"),
        ("news", "Your morning news", "5 stories on technology and markets.", 0.4, "sent"),
        ("travel", "Lisbon in 9 days", "You haven't booked a place to stay yet.", 1.2, "sent"),
        ("task", "Reminder: Submit expenses", "Due today.", 2.1, "sent"),
        ("weather", "Strong wind warning", "Gusts up to 70 km/h tonight.", 3.4, "failed"),
        ("email", "Bill due: car insurance", "€412 due on Friday.", 4.2, "sent"),
        ("news", "Your morning news", "4 stories on technology.", 5.4, "sent"),
        ("notification", "Quiet hours ended", "3 alerts were held overnight.", 6.3, "sent"),
    ]
    for agent, title, body, days, status in alerts:
        created = now - timedelta(days=days)
        ok = status == "sent"
        rows.append(Notification(owner_user_id=uid, source_agent=agent, title=title, body=body,
                                 channels=["push"], status=status, attempts=1 if ok else 3,
                                 results={"push": {
                                     "ok": ok, "detail": "delivered" if ok else "device offline"}},
                                 deliver_after=created, created_at=created,
                                 sent_at=created if ok else None))

    rows.append(Reminder(owner_user_id=uid, title="Pay electricity bill", remind_at=today,
                         status="scheduled", created_at=now - timedelta(hours=2)))

    start = (now + timedelta(days=9)).date()
    rows.append(Trip(owner_user_id=uid, destination="Lisbon, Lisbon, Portugal", country_code="PT",
                     latitude=38.7223, longitude=-9.1393, timezone="Europe/Lisbon",
                     start_date=start, end_date=start + timedelta(days=4), travellers=2,
                     budget_style="mid", interests=["food", "history", "views"],
                     notes="Sample trip", flights_booked=True, stay_booked=False))
    return rows


async def load() -> int:
    async with SessionLocal() as db:
        if await db.scalar(select(AuditLog).where(AuditLog.action == MANIFEST_ACTION).limit(1)):
            print("Sample data is already loaded. Use `reload` to refresh it, or `reset`.")
            return 1
        admins = await _admins(db)
        if not admins:
            print("No admin account yet. Run `python -m app.admin create-admin EMAIL` first.",
                  file=sys.stderr)
            return 1
        rng = random.Random(7)  # noqa: S311 - sample data, not security
        now = utcnow()
        owner = admins[0]

        # 1. Sample people, with roles and sign-in history.
        people: list[User] = []
        for name, role, status, joined_days in PEOPLE:
            email = _email(name)
            if await db.scalar(select(User.id).where(User.email == email)):
                continue
            joined = _at(now, joined_days, 10, rng)
            user = User(email=email, email_verified=True, display_name=name, status=status,
                        created_at=joined)
            db.add(user)
            await db.flush()
            db.add(Profile(user_id=user.id, timezone="Europe/London"))
            db.add(OAuthIdentity(user_id=user.id, provider="google",
                                 provider_subject=f"sample-{user.id}", email_at_provider=email,
                                 created_at=joined))
            await roles.give_default_roles(db, user)
            db.add(AuditLog(owner_user_id=user.id, actor="user", action="user.registered",
                            created_at=joined, details=SAMPLE))
            if role == "admin":
                await roles.grant(db, user, roles.ADMIN, owner.id)  # also writes role.granted
            people.append(user)

        # 2. Sign-ins over the last 14 days; more people each week, as a growing app would see.
        last_login: dict[uuid.UUID, datetime] = {}
        for days_back in range(13, -1, -1):
            chance = 0.45 + (13 - days_back) * 0.03
            for user in people + admins:
                if user.status != "active" and days_back < 6:
                    continue
                if user.created_at > now - timedelta(days=days_back):
                    continue
                if user in admins or rng.random() < chance:
                    at = _at(now, days_back, rng.randint(7, 21), rng)
                    db.add(AuditLog(owner_user_id=user.id, actor="user", action="auth.sign_in",
                                    target="password" if user in admins else "google",
                                    created_at=at, details=SAMPLE))
                    last_login[user.id] = max(at, last_login.get(user.id, at))
        for user in people:
            user.last_login_at = last_login.get(user.id)

        # 3. Other account events an admin would review.
        by_name = {u.display_name: u for u in people}
        events = [
            ("Jordan Lee", "system", "auth.password_locked", None, 6.2),
            ("Jordan Lee", f"user:{owner.id}", "account.disabled", None, 6.0),
            ("Olivia Rossi", f"user:{owner.id}", "account.disabled", None, 2.5),
            ("Priya Shah", "user", "approval.executed", "task.create", 0.03),
            ("Chen Wei", "user", "integration.connected", "google:gmail", 1.4),
            ("Fatima Noor", "user", "approval.rejected", "reminder.create", 0.6),
            ("Lucas Silva", "user", "auth.password_changed", None, 3.1),
            ("Noah Kim", "user", "whatsapp.opted_in", None, 4.2),
            ("Arjun Rao", "user", "task.completed", None, 0.2),
            ("Grace Okafor", "user", "integration.connected", "google:calendar", 0.9),
        ]
        for name, actor, action, target, days in events:
            if name in by_name:
                db.add(AuditLog(owner_user_id=by_name[name].id, actor=actor, action=action,
                                target=target, created_at=now - timedelta(days=days),
                                details=SAMPLE))

        # 4. Agent activity for the sample people (counts on the admin overview).
        for user in people:
            for _ in range(rng.randint(2, 7)):
                agent = rng.choice(AGENTS)
                created = now - timedelta(days=rng.uniform(0, 7))
                db.add(Notification(owner_user_id=user.id, source_agent=agent,
                                    title=f"{agent.title()} update", channels=["push"],
                                    status="sent", attempts=1, results={"push": {"ok": True}},
                                    deliver_after=created, created_at=created, sent_at=created))
            for _ in range(rng.randint(1, 4)):
                db.add(Task(owner_user_id=user.id, title="Sample task", priority="normal",
                            source_agent=rng.choice(["task", "email", "travel", "user"]),
                            created_at=now - timedelta(days=rng.uniform(0, 7))))

        # 5. A full week for every real admin, then remember what was added.
        added: dict[str, list[str]] = {"tasks": [], "approvals": [], "notifications": [],
                                       "reminders": [], "trips": []}
        keys = {Task: "tasks", Approval: "approvals", Notification: "notifications",
                Reminder: "reminders", Trip: "trips"}
        admin_rows: list[Any] = []
        for admin in admins:
            admin_rows += _admin_data(admin, now, rng)
        db.add_all(admin_rows)
        await db.flush()
        for row in admin_rows:
            added[keys[type(row)]].append(str(row.id))

        db.add(AuditLog(owner_user_id=None, actor="seed", action=MANIFEST_ACTION,
                        details={"people": [str(u.id) for u in people], **added}))
        await db.commit()
        print(f"Added {len(people)} sample people and a week of data for "
              f"{len(admins)} admin account(s): {', '.join(a.email for a in admins)}.")
        return 0


async def reset() -> int:
    async with SessionLocal() as db:
        manifests = (await db.scalars(
            select(AuditLog).where(AuditLog.action == MANIFEST_ACTION))).all()
        removed = 0
        for manifest in manifests:
            d = manifest.details or {}
            for model, key in ((Reminder, "reminders"), (Notification, "notifications"),
                               (Approval, "approvals"), (Task, "tasks"), (Trip, "trips")):
                ids = [uuid.UUID(i) for i in d.get(key, [])]
                if ids:
                    removed += (await db.execute(delete(model).where(model.id.in_(ids)))).rowcount
            await db.delete(manifest)
        # Sample people (and, through cascades, everything they own).
        sample_emails = [_email(p[0]) for p in PEOPLE]
        people = (await db.execute(delete(User).where(User.email.in_(sample_emails)))).rowcount
        # Audit entries it added for real accounts (sample people's went with them).
        await db.execute(delete(AuditLog).where(AuditLog.details["sample"].astext == "true"))
        await db.commit()
        print(f"Removed {people} sample people and {removed} sample rows.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.seed")
    parser.add_argument("command", choices=["load", "reset", "reload"])
    args = parser.parse_args()
    if get_settings().app_env == "production":
        print("Refusing to add sample data in production.", file=sys.stderr)
        return 1
    if args.command == "reset":
        return asyncio.run(reset())
    if args.command == "reload":
        return asyncio.run(_reload())
    return asyncio.run(load())


async def _reload() -> int:
    await reset()
    return await load()


if __name__ == "__main__":
    sys.exit(main())
