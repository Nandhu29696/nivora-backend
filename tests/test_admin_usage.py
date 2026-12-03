"""Admin usage page: model tokens and cost per agent, outside-service calls, prices."""

import json

import httpx
from httpx import AsyncClient

from app.core.config import get_settings
from app.integrations import open_meteo
from app.services import llm, usage
from tests.test_admin_overview import _admin


async def test_usage_tracks_tokens_cost_and_services(client: AsyncClient, db_session_factory,
                                                    monkeypatch) -> None:
    monkeypatch.setattr(usage, "session_factory", db_session_factory)
    s = get_settings()
    monkeypatch.setattr(s, "llm_base_url", "https://llm.test/v1")
    monkeypatch.setattr(s, "llm_model_general", "model-x")
    monkeypatch.setattr(s, "llm_model_fast", "")

    def model(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(
                {"kind": "reminder", "days": [4], "time": "17:00", "message": "plan"})}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 300}})

    monkeypatch.setattr(llm, "transport", httpx.MockTransport(model))
    monkeypatch.setattr(open_meteo, "transport", httpx.MockTransport(
        lambda r: httpx.Response(503)))
    h = await _admin(client, db_session_factory)

    # A rule parsed through /assistant counts for the Assistant; a place search for Weather.
    res = await client.post("/api/v1/assistant/rules/parse", headers=h,
                            json={"text": "every friday at 5pm remind me to plan"})
    assert res.status_code == 200, res.text
    await client.get("/api/v1/weather/search?q=Leeds", headers=h)

    price = await client.put("/api/v1/admin/usage/prices", headers=h, json={
        "model": "model-x", "input_per_million": 2.0, "output_per_million": 10.0})
    assert price.status_code == 200

    body = (await client.get("/api/v1/admin/usage?days=7", headers=h)).json()
    assert body["totals"]["calls"] == 1
    assert body["totals"]["prompt_tokens"] == 1200 and body["totals"]["completion_tokens"] == 300
    assert abs(body["totals"]["cost_usd"] - (1200 * 2 + 300 * 10) / 1e6) < 1e-9
    agents = {a["key"]: a for a in body["agents"]}
    assert agents["assistant"]["llm"]["calls"] == 1
    assert agents["weather"]["api"] == [
        {"service": "open_meteo", "calls": 1, "errors": 1,
         "avg_latency_ms": agents["weather"]["api"][0]["avg_latency_ms"]}]
    assert {"task", "email", "news", "travel", "health", "system"} <= set(agents)
    model_row = next(m for m in body["models"] if m["model"] == "model-x")
    assert model_row["input_per_million"] == 2.0
    assert set(model_row["profiles"]) == {"fast", "general"}
    services = {sv["key"]: sv for sv in body["services"]}
    assert services["llm"]["endpoint"] == "llm.test" and services["llm"]["configured"]
    assert services["open_meteo"]["errors"] == 1
    assert len(body["daily"]) == 8 and body["daily"][-1]["prompt_tokens"] == 1200
    assert "api_key" not in json.dumps(body).lower()


async def test_usage_is_admin_only(client: AsyncClient) -> None:
    res = await client.post("/api/v1/auth/dev-login", json={"email": "member@example.com"})
    h = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert (await client.get("/api/v1/admin/usage", headers=h)).status_code == 403
    assert (await client.put("/api/v1/admin/usage/prices", headers=h, json={
        "model": "m", "input_per_million": 1, "output_per_million": 1})).status_code == 403


async def test_approved_action_counts_against_the_proposing_agent(
        client: AsyncClient, db_session_factory, monkeypatch) -> None:
    """An approved action runs under /approvals, but its outside calls belong to its agent."""
    from pydantic import BaseModel
    from sqlalchemy import select

    from app.agents.base import AutonomyLevel, ProposedAction
    from app.models import User
    from app.services import approvals

    seen: list[str] = []

    class Empty(BaseModel):
        pass

    async def run(db, user_id, approval_id, payload) -> dict:
        seen.append(usage.current_agent())
        return {}

    monkeypatch.setitem(approvals.POLICY, "test.ping", AutonomyLevel.L2_ACT)
    monkeypatch.setitem(approvals.PAYLOAD_MODELS, "test.ping", Empty)
    monkeypatch.setitem(approvals.EXECUTORS, "test.ping", run)
    await _admin(client, db_session_factory, email="owner@example.org")
    async with db_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "owner@example.org"))
        a = await approvals.create_proposal(db, user.id, "email", ProposedAction(
            action_type="test.ping", level=AutonomyLevel.L2_ACT, summary="ping"))
        with usage.acting_as("assistant"):  # what the /approvals route sets
            await approvals.approve(db, user.id, a.id, a.payload_hash)
        assert usage.current_agent() == "system"
    assert seen == ["email"]
