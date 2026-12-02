"""Admin CLI operations."""

from sqlalchemy import select

from app import admin
from app.auth import passwords
from app.models import User


async def test_set_password_enables_password_login_for_existing_account(
    db_session_factory, monkeypatch
) -> None:
    email = "google-user@example.com"
    monkeypatch.setattr(admin, "SessionLocal", db_session_factory)
    async with db_session_factory() as db:
        user = User(email=email, email_verified=True, status="active")
        db.add(user)
        await db.commit()
        user_id = user.id

    assert await admin.set_password(email, "lisbon-trip-2026") == 0

    async with db_session_factory() as db:
        user = await db.scalar(select(User).where(User.id == user_id))
        assert user is not None
        authenticated = await passwords.authenticate(db, email, "lisbon-trip-2026")
        assert authenticated.id == user_id
