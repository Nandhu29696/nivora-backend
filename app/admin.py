"""Admin command line, run on the server or your PC:

    uv run python -m app.admin create-admin you@example.com [--name "Your Name"]
    uv run python -m app.admin set-password you@example.com
    uv run python -m app.admin grant you@example.com
    uv run python -m app.admin revoke someone@example.com
    uv run python -m app.admin list

create-admin makes an email + password account with the admin role, or gives an existing
account the admin role. A new account gets a random temporary password, shown once: sign in
with it and change it in Settings > Account.
"""

import argparse
import asyncio
import getpass
import secrets
import string
import sys

from sqlalchemy import func, select, update

from app.auth import passwords, roles
from app.core.database import SessionLocal
from app.models import AuditLog, AuthSession, OAuthIdentity, Profile, Role, User, UserRole
from app.models.base import utcnow


def _temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(14))
    return f"{core}-{secrets.randbelow(90) + 10}"  # letters, digits and a symbol


async def _find(db, email: str) -> User | None:  # type: ignore[no-untyped-def]
    return await db.scalar(select(User).where(func.lower(User.email) == email.lower()))


async def create_admin(email: str, name: str | None) -> int:
    async with SessionLocal() as db:
        user = await _find(db, email)
        if user is not None:
            added = await roles.grant(db, user, roles.ADMIN, None)
            await db.commit()
            print(f"{email} already has an account; admin role "
                  f"{'granted' if added else 'was already there'}.")
            return 0
        now = utcnow()
        temporary = _temporary_password()
        user = User(email=email, email_verified=False, display_name=name or "Admin",
                    last_login_at=None, status="active")
        db.add(user)
        await db.flush()
        await passwords.set_password(db, user, temporary)
        db.add(Profile(user_id=user.id))
        db.add(OAuthIdentity(user_id=user.id, provider="password",
                             provider_subject=email.lower(), email_at_provider=email,
                             last_used_at=now))
        await roles.give_default_roles(db, user)
        await roles.grant(db, user, roles.ADMIN, None)
        await db.commit()
        print(f"Created admin account {email}.")
        print(f"Temporary password (shown once): {temporary}")
        print("Sign in with it, then change it in Settings > Account > Change password.")
        return 0


async def set_password(email: str, new_password: str) -> int:
    async with SessionLocal() as db:
        user = await _find(db, email)
        if user is None:
            print(f"No account with email {email}", file=sys.stderr)
            return 1
        try:
            await passwords.set_password(db, user, new_password)
        except passwords.PasswordPolicyError as exc:
            print(str(exc), file=sys.stderr)
            return 1

        identity = await db.scalar(select(OAuthIdentity).where(
            OAuthIdentity.provider == "password",
            OAuthIdentity.provider_subject == email.lower()))
        if identity is not None and identity.user_id != user.id:
            print(f"Password identity for {email} belongs to another account.", file=sys.stderr)
            return 1
        if identity is None:
            identity = await db.scalar(select(OAuthIdentity).where(
                OAuthIdentity.provider == "password", OAuthIdentity.user_id == user.id))
        if identity is None:
            db.add(OAuthIdentity(user_id=user.id, provider="password",
                                 provider_subject=email.lower(), email_at_provider=user.email,
                                 last_used_at=None))
        elif identity.provider_subject != email.lower():
            identity.provider_subject = email.lower()
            identity.email_at_provider = user.email

        await db.execute(
            update(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
            ).values(revoked_at=utcnow())
        )
        db.add(AuditLog(owner_user_id=user.id, actor="admin_cli",
                        action="auth.password_reset"))
        await db.commit()
        print(f"Password set for {user.email}; all active sessions were signed out.")
        return 0


async def change(email: str, grant: bool) -> int:
    async with SessionLocal() as db:
        user = await _find(db, email)
        if user is None:
            print(f"No account with email {email}", file=sys.stderr)
            return 1
        try:
            changed = (await roles.grant(db, user, roles.ADMIN, None) if grant
                       else await roles.revoke(db, user, roles.ADMIN, None))
        except roles.RoleError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        await db.commit()
        print(f"{email}: admin {'granted' if grant else 'removed'}"
              + ("" if changed else " (no change)"))
        return 0


async def list_admins() -> int:
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(User.email, User.status).join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id).where(Role.name == roles.ADMIN)
            .order_by(User.email))).all()
        for email, state in rows:
            print(f"{email}  ({state})")
        if not rows:
            print("No admins yet.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="create an admin account (or promote one)")
    create.add_argument("email")
    create.add_argument("--name")
    sub.add_parser("set-password", help="set or reset an account password").add_argument("email")
    sub.add_parser("grant", help="give an account the admin role").add_argument("email")
    sub.add_parser("revoke", help="remove the admin role").add_argument("email")
    sub.add_parser("list", help="list admins")
    args = parser.parse_args()
    if args.command == "create-admin":
        return asyncio.run(create_admin(args.email.strip(), args.name))
    if args.command == "set-password":
        new_password = getpass.getpass("New password: ")
        confirmation = getpass.getpass("Confirm new password: ")
        if new_password != confirmation:
            print("Passwords do not match.", file=sys.stderr)
            return 1
        return asyncio.run(set_password(args.email.strip(), new_password))
    if args.command in {"grant", "revoke"}:
        return asyncio.run(change(args.email.strip(), args.command == "grant"))
    return asyncio.run(list_admins())


if __name__ == "__main__":
    sys.exit(main())
