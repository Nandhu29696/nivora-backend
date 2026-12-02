"""Roles and the admin area: defaults, ADMIN_EMAILS for verified emails only, server-side
checks, guard rails (last admin, self), disabling accounts, and the admin CLI."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.auth import roles
from app.core.config import get_settings
from app.models import AuditLog, User

PASSWORD = "correct-horse-42"


async def _register(client: AsyncClient, email: str) -> dict:
    res = await client.post("/api/v1/auth/register", json={
        "email": email, "password": PASSWORD, "display_name": email.split("@")[0]})
    assert res.status_code == 201, res.text
    return res.json()


def _h(pair: dict) -> dict:
    return {"Authorization": f"Bearer {pair['access_token']}"}


async def _make_admin(db_session_factory, email: str) -> None:
    async with db_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == email))
        await roles.grant(db, user, roles.ADMIN, None)
        await db.commit()


async def test_new_accounts_get_the_user_role(client: AsyncClient) -> None:
    pair = await _register(client, "sam@example.com")
    assert pair["user"]["roles"] == ["user"]
    me = (await client.get("/api/v1/me", headers=_h(pair))).json()
    assert me["roles"] == ["user"]
    dev = (await client.post("/api/v1/auth/dev-login", json={"email": "dev@example.com"})).json()
    assert dev["user"]["roles"] == ["user"]


async def test_admin_emails_only_for_verified_emails(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_emails", ["boss@example.com"])
    # A password account can't prove it owns the address, so the list doesn't apply.
    pair = await _register(client, "boss@example.com")
    assert pair["user"]["roles"] == ["user"]
    # Dev sign-in marks emails unverified too.
    dev = (await client.post("/api/v1/auth/dev-login", json={"email": "boss2@example.com"})).json()
    assert dev["user"]["roles"] == ["user"]


async def test_admin_api_is_admin_only(client: AsyncClient, db_session_factory) -> None:
    user = await _register(client, "sam@example.com")
    for method, url in [
        ("get", "/api/v1/admin/users"),
        ("get", "/api/v1/admin/stats"),
        ("get", "/api/v1/admin/roles"),
        ("get", "/api/v1/admin/operations"),
        ("get", "/api/v1/admin/audit"),
        ("get", "/api/v1/admin/request-logs"),
    ]:
        assert (await client.request(method, url, headers=_h(user))).status_code == 403
        assert (await client.request(method, url)).status_code == 401


async def test_admin_lists_users_and_changes_roles(client: AsyncClient,
                                                   db_session_factory) -> None:
    await _register(client, "admin@example.com")
    sam = await _register(client, "sam@example.com")
    await _make_admin(db_session_factory, "admin@example.com")
    admin = (await client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": PASSWORD})).json()
    assert admin["user"]["roles"] == ["admin", "user"]
    h = _h(admin)

    page = (await client.get("/api/v1/admin/users?q=sam", headers=h)).json()
    assert page["total"] == 1 and page["users"][0]["email"] == "sam@example.com"
    assert page["users"][0]["sign_in_methods"] == ["password"]
    stats = (await client.get("/api/v1/admin/stats", headers=h)).json()
    assert stats["users"] == 2 and stats["admins"] == 1
    role_list = {r["name"]: r["users"] for r in
                 (await client.get("/api/v1/admin/roles", headers=h)).json()}
    assert role_list == {"user": 2, "admin": 1}

    sam_id = sam["user"]["id"]
    res = await client.post(f"/api/v1/admin/users/{sam_id}/roles", headers=h,
                            json={"role": "admin", "grant": True})
    assert res.json()["roles"] == ["admin", "user"]
    res = await client.post(f"/api/v1/admin/users/{sam_id}/roles", headers=h,
                            json={"role": "admin", "grant": False})
    assert res.json()["roles"] == ["user"]
    res = await client.post(f"/api/v1/admin/users/{sam_id}/roles", headers=h,
                            json={"role": "user", "grant": False})
    assert res.status_code == 409
    res = await client.post(f"/api/v1/admin/users/{sam_id}/roles", headers=h,
                            json={"role": "superuser", "grant": True})
    assert res.status_code == 409

    async with db_session_factory() as db:
        actions = [a.action for a in (await db.scalars(
            select(AuditLog).where(AuditLog.action.like("role.%")))).all()]
    assert actions.count("role.granted") >= 2 and "role.revoked" in actions


async def test_admins_cant_lock_themselves_out(client: AsyncClient, db_session_factory) -> None:
    admin = await _register(client, "admin@example.com")
    await _make_admin(db_session_factory, "admin@example.com")
    h, me = _h(admin), admin["user"]["id"]
    res = await client.post(f"/api/v1/admin/users/{me}/roles", headers=h,
                            json={"role": "admin", "grant": False})
    assert res.status_code == 409 and "your own" in res.json()["detail"]
    res = await client.post(f"/api/v1/admin/users/{me}/status", headers=h,
                            json={"status": "disabled"})
    assert res.status_code == 409


async def test_last_admin_cannot_be_removed(db_session_factory, client: AsyncClient) -> None:
    await _register(client, "only@example.com")
    await _make_admin(db_session_factory, "only@example.com")
    async with db_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "only@example.com"))
        with pytest.raises(roles.RoleError, match="at least one admin"):
            await roles.revoke(db, user, roles.ADMIN, None)


async def test_disabling_signs_out_and_blocks_sign_in(client: AsyncClient,
                                                      db_session_factory) -> None:
    admin = await _register(client, "admin@example.com")
    sam = await _register(client, "sam@example.com")
    await _make_admin(db_session_factory, "admin@example.com")
    url = f"/api/v1/admin/users/{sam['user']['id']}/status"
    res = await client.post(url, headers=_h(admin), json={"status": "disabled"})
    assert res.status_code == 200 and res.json()["status"] == "disabled"

    assert (await client.get("/api/v1/me", headers=_h(sam))).status_code == 401
    refresh = await client.post("/api/v1/auth/refresh",
                                json={"refresh_token": sam["refresh_token"]})
    assert refresh.status_code == 401
    login = await client.post("/api/v1/auth/login",
                              json={"email": "sam@example.com", "password": PASSWORD})
    assert login.status_code == 401  # same message as a wrong password

    res = await client.post(url, headers=_h(admin), json={"status": "active"})
    assert res.json()["status"] == "active"
    login = await client.post("/api/v1/auth/login",
                              json={"email": "sam@example.com", "password": PASSWORD})
    assert login.status_code == 200


async def test_profile_phone(client: AsyncClient) -> None:
    pair = await _register(client, "sam@example.com")
    res = await client.patch("/api/v1/me", headers=_h(pair), json={"phone": "+44 7700 900123"})
    assert res.status_code == 200 and res.json()["profile"]["phone"] == "+44 7700 900123"
    bad = await client.patch("/api/v1/me", headers=_h(pair), json={"phone": "call me"})
    assert bad.status_code == 422
    res = await client.patch("/api/v1/me", headers=_h(pair), json={"phone": ""})
    assert res.json()["profile"]["phone"] is None
