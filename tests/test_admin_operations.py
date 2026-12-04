"""Admin operations telemetry and its bounded history."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app import worker
from app.auth import roles
from app.main import app
from app.models import AuditLog, JobExecution, JobRun, RequestLog, User, WorkerHeartbeat
from app.models.base import utcnow

PASSWORD = "correct-horse-42"


async def _register(client: AsyncClient, email: str) -> dict:
    response = await client.post("/api/v1/auth/register", json={
        "email": email, "password": PASSWORD, "display_name": email.split("@")[0]})
    assert response.status_code == 201, response.text
    return response.json()


async def _admin_headers(client: AsyncClient, db_session_factory) -> tuple[dict, uuid.UUID]:
    pair = await _register(client, "ops-admin@example.com")
    async with db_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "ops-admin@example.com"))
        assert user is not None
        await roles.grant(db, user, roles.ADMIN, None)
        await db.commit()
        user_id = user.id
    login = await client.post("/api/v1/auth/login", json={
        "email": pair["user"]["email"], "password": PASSWORD})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, user_id


async def test_job_wrapper_records_timing_and_only_keeps_meaningful_history(
    db_session_factory, monkeypatch
) -> None:
    monkeypatch.setattr(worker, "SessionLocal", db_session_factory)
    monkeypatch.setattr(worker, "JOB_HISTORY_LIMIT", 1)

    async def worked(_db, _now) -> int:
        return 2

    async def failed(_db, _now) -> int:
        raise RuntimeError("internal detail is not persisted")

    assert await worker._job("test_work", worked) == 2
    assert await worker._job("test_work", worked) == 2
    assert await worker._job("test_failure", failed) == 0

    async with db_session_factory() as db:
        work = await db.get(JobRun, "test_work")
        error = await db.get(JobRun, "test_failure")
        history = (await db.scalars(select(JobExecution).order_by(JobExecution.job_name))).all()
    assert work is not None and work.last_status == "succeeded"
    assert work.last_duration_ms is not None and work.last_duration_ms >= 0
    assert error is not None and error.last_status == "failed"
    assert error.last_error_type == "RuntimeError"
    assert [(run.job_name, run.status) for run in history] == [
        ("test_failure", "failed"), ("test_work", "succeeded")]
    assert all(run.error_type != "internal detail is not persisted" for run in history)


async def test_request_middleware_stores_only_failed_api_metadata(
    client: AsyncClient, db_session_factory
) -> None:
    original_factory = app.state.telemetry_session_factory
    app.state.telemetry_session_factory = db_session_factory
    try:
        response = await client.get("/api/v1/not-found?token=must-not-be-stored")
        assert response.status_code == 404
    finally:
        app.state.telemetry_session_factory = original_factory

    async with db_session_factory() as db:
        entry = await db.scalar(select(RequestLog))
    assert entry is not None
    assert entry.request_id == response.headers["X-Request-ID"]
    assert entry.path == "/api/v1/not-found"
    assert "must-not-be-stored" not in entry.path


async def test_admin_operations_and_filtered_logs(client: AsyncClient, db_session_factory) -> None:
    headers, owner_id = await _admin_headers(client, db_session_factory)
    now = utcnow()
    async with db_session_factory() as db:
        db.add(JobRun(
            name="gmail", last_started_at=now, last_completed_at=now,
            last_duration_ms=125, last_status="succeeded", last_result_count=3))
        db.add(JobExecution(
            job_name="gmail", started_at=now, completed_at=now, duration_ms=125,
            status="succeeded", result_count=3))
        db.add(WorkerHeartbeat(
            worker_id="worker-test", started_at=now, last_seen_at=now,
            poll_seconds=15, status="running"))
        db.add(AuditLog(
            owner_user_id=owner_id, actor=f"user:{owner_id}", action="account.updated",
            target="profile", details={}))
        db.add(RequestLog(
            request_id="request-test-1234", method="GET", path="/api/v1/tasks",
            status_code=503, duration_ms=2300, occurred_at=now))
        await db.commit()

    response = await client.get("/api/v1/admin/operations", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["jobs"][0]["name"] == "gmail"
    assert body["jobs"][0]["last_duration_ms"] == 125
    assert body["recent_runs"][0]["result_count"] == 3
    assert body["workers"][0]["online"] is True

    audit = await client.get("/api/v1/admin/audit?q=account.updated", headers=headers)
    assert audit.status_code == 200
    assert len(audit.json()) == 1
    assert audit.json()[0]["action"] == "account.updated"

    logs = await client.get("/api/v1/admin/request-logs?q=%2Fapi%2Fv1%2Ftasks&status_code=503",
                            headers=headers)
    assert logs.status_code == 200
    assert len(logs.json()) == 1
    assert logs.json()[0]["request_id"] == "request-test-1234"


@pytest.mark.parametrize("path", ["/api/v1/admin/operations", "/api/v1/admin/audit",
                                  "/api/v1/admin/request-logs"])
async def test_operations_endpoints_reject_non_admins(client: AsyncClient, path: str) -> None:
    member = await _register(client, "member@example.com")
    headers = {"Authorization": f"Bearer {member['access_token']}"}
    denied = await client.get(path, headers=headers)
    assert denied.status_code == 403


async def test_admin_lists_page_with_totals_and_sort(client, db_session_factory) -> None:  # type: ignore[no-untyped-def]
    h, _ = await _admin_headers(client, db_session_factory)
    for name in ("zed", "amy", "kim"):
        await _register(client, f"{name}@example.com")
    page = (await client.get("/api/v1/admin/users?sort=name&order=asc&limit=2", headers=h)).json()
    assert page["total"] >= 4 and len(page["users"]) == 2
    assert page["users"][0]["email"] == "amy@example.com"
    rest = (await client.get("/api/v1/admin/users?sort=name&order=asc&limit=2&offset=2",
                             headers=h)).json()
    assert {u["email"] for u in page["users"]}.isdisjoint({u["email"] for u in rest["users"]})

    audit = await client.get("/api/v1/admin/audit?limit=1", headers=h)
    assert audit.status_code == 200 and int(audit.headers["x-total-count"]) >= len(audit.json())
    logs = await client.get("/api/v1/admin/request-logs?limit=1", headers=h)
    assert logs.status_code == 200 and "x-total-count" in logs.headers
