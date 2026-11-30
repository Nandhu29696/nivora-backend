"""Email + password accounts (Argon2id), alongside Google sign-in.

- Login errors are identical for "no such email" and "wrong password", and an unknown
  email still pays for one hash, so responses don't reveal who has an account.
- 5 failed attempts lock the account for 15 minutes.
- Registering an email that already belongs to an account is refused, not merged, so
  nobody can pre-register someone else's email and later take over their Google account.
"""

import re
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.models import AuditLog, OAuthIdentity, PasswordCredential, Profile, User
from app.models.base import utcnow

_hasher = PasswordHasher()  # Argon2id with the library's current recommended parameters
_DUMMY_HASH = _hasher.hash("not-a-real-password-used-for-timing")

MAX_FAILED = 5
LOCK_FOR = timedelta(minutes=15)
LOGIN_FAILED = "Email or password is incorrect"

_COMMON = {
    "password", "password1", "password123", "123456789", "1234567890", "qwertyuiop",
    "iloveyou", "letmein123", "welcome123", "abc123456", "qwerty123", "11111111",
}


class PasswordPolicyError(ValueError):
    pass


def check_policy(password: str, email: str) -> None:
    if len(password) < 10:
        raise PasswordPolicyError("Use at least 10 characters")
    if len(password) > 128:
        raise PasswordPolicyError("Use at most 128 characters")
    lowered = password.lower()
    if lowered in _COMMON or len(set(lowered)) < 4:
        raise PasswordPolicyError("That password is too easy to guess")
    if lowered == email.lower() or lowered == email.split("@")[0].lower():
        raise PasswordPolicyError("Don't use your email as your password")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[^A-Za-z]", password):
        raise PasswordPolicyError("Mix letters with numbers or symbols")


async def _hash(password: str) -> str:
    return await run_in_threadpool(_hasher.hash, password)


async def _verify(stored: str, password: str) -> bool:
    try:
        return await run_in_threadpool(_hasher.verify, stored, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def register(db: AsyncSession, email: str, password: str, display_name: str) -> User:
    email = email.strip()
    check_policy(password, email)
    taken = await db.scalar(select(User.id).where(func.lower(User.email) == email.lower()))
    if taken:
        raise AuthError("An account with this email already exists. Sign in instead.")
    user = User(email=email, email_verified=False, display_name=display_name.strip() or None,
                last_login_at=utcnow())
    db.add(user)
    await db.flush()
    db.add(Profile(user_id=user.id))
    db.add(OAuthIdentity(user_id=user.id, provider="password",
                         provider_subject=email.lower(), email_at_provider=email,
                         last_used_at=utcnow()))
    db.add(PasswordCredential(user_id=user.id, password_hash=await _hash(password)))
    db.add(AuditLog(owner_user_id=user.id, actor="user", action="user.registered",
                    details={"provider": "password"}))
    await db.flush()
    await db.refresh(user, ["profile"])
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    now = utcnow()
    identity = await db.scalar(select(OAuthIdentity).where(
        OAuthIdentity.provider == "password",
        OAuthIdentity.provider_subject == email.strip().lower()))
    cred = await db.get(PasswordCredential, identity.user_id) if identity else None
    if cred is None:
        await _verify(_DUMMY_HASH, password)  # same cost as a real check
        raise AuthError(LOGIN_FAILED)
    if cred.locked_until and cred.locked_until > now:
        raise AuthError("Too many attempts. Try again in a few minutes.")

    if not await _verify(cred.password_hash, password):
        cred.failed_attempts += 1
        if cred.failed_attempts >= MAX_FAILED:
            cred.locked_until = now + LOCK_FOR
            cred.failed_attempts = 0
            db.add(AuditLog(owner_user_id=cred.user_id, actor="system",
                            action="auth.password_locked"))
        await db.commit()
        raise AuthError(LOGIN_FAILED)

    cred.failed_attempts = 0
    cred.locked_until = None
    if _hasher.check_needs_rehash(cred.password_hash):
        cred.password_hash = await _hash(password)
    user = await db.get_one(User, cred.user_id)
    if user.status != "active":
        raise AuthError(LOGIN_FAILED)
    identity.last_used_at = now
    user.last_login_at = now
    await db.flush()
    await db.refresh(user, ["profile"])
    return user


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> None:
    cred = await db.get(PasswordCredential, user.id)
    if cred is None or not await _verify(cred.password_hash, current):
        raise AuthError("Current password is incorrect")
    check_policy(new, user.email)
    cred.password_hash = await _hash(new)
    db.add(AuditLog(owner_user_id=user.id, actor="user", action="auth.password_changed"))


async def has_password(db: AsyncSession, user_id) -> bool:  # type: ignore[no-untyped-def]
    return await db.get(PasswordCredential, user_id) is not None


async def verify_current(db: AsyncSession, user: User, password: str) -> bool:
    cred = await db.get(PasswordCredential, user.id)
    if cred is None:
        await _verify(_DUMMY_HASH, password)
        return False
    return await _verify(cred.password_hash, password)
