"""Admin: the agents, the services they call, and what they spend (tokens and cost).

Numbers come from app.services.usage (one row per model or service call, no content).
Costs are estimates: tokens times the per-model prices an admin sets here.
"""

from datetime import date, datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.specialists import ALL_AGENTS
from app.api.deps import CurrentUser, require_role
from app.auth import roles
from app.core.config import get_settings
from app.core.database import get_db
from app.integrations import connections
from app.models import ApiUsage, Approval, AuditLog, LlmPrice, Notification, Task
from app.models.base import utcnow
from app.services import llm

router = APIRouter(prefix="/admin", tags=["admin"])
admin_only = require_role(roles.ADMIN)


# ---- what exists ------------------------------------------------------------------------

SERVICES: dict[str, dict[str, str]] = {
    "llm": {"label": "AI model", "purpose": "Summaries, drafts, plans and suggestions",
            "pricing": "Paid per token (set prices below)"},
    "gmail": {"label": "Gmail API", "purpose": "Read mail and save drafts",
              "pricing": "Free within Google's quota"},
    "google_calendar": {"label": "Google Calendar API", "purpose": "Read calendar events",
                        "pricing": "Free within Google's quota"},
    "google_account": {"label": "Google sign-in", "purpose": "Sign-in, tokens and account email",
                       "pricing": "Free"},
    "open_meteo": {"label": "Open-Meteo", "purpose": "Forecasts and place search",
                   "pricing": "Free for non-commercial use"},
    "news_feeds": {"label": "News RSS feeds", "purpose": "Headlines from BBC, Guardian and others",
                   "pricing": "Free"},
    "expo_push": {"label": "Expo push", "purpose": "Phone notifications (FCM and APNs)",
                  "pricing": "Free tier"},
    "web_push": {"label": "Web Push", "purpose": "Browser notifications", "pricing": "Free"},
    "smtp": {"label": "Email sending (SMTP)", "purpose": "Alert and digest emails",
             "pricing": "Depends on your email provider"},
    "whatsapp": {"label": "WhatsApp Cloud API", "purpose": "WhatsApp alerts",
                 "pricing": "Paid per conversation (Meta)"},
}

AGENT_SERVICES: dict[str, list[str]] = {
    "task": ["google_calendar"],
    "notification": ["expo_push", "web_push", "smtp", "whatsapp"],
    "weather": ["open_meteo"],
    "email": ["gmail", "llm"],
    "news": ["news_feeds", "llm"],
    "travel": ["open_meteo", "llm"],
    "health": ["llm", "open_meteo"],
    "assistant": ["llm", "open_meteo"],
    "system": ["google_account", "smtp"],
}

EXTRA_AGENTS = {
    "assistant": ("Assistant", "Routes questions to the right agent, runs standing rules and "
                               "builds the morning brief.", ["Ask", "Rules", "Morning brief"]),
    "system": ("System", "Sign-in, account emails and connecting Google accounts.",
               ["Sign-in", "Connections"]),
}


def _host(url: str) -> str | None:
    return urlparse(url).hostname if url else None


def _configured(key: str) -> bool:
    s = get_settings()
    return {
        "llm": llm.is_configured("general") or llm.is_configured("fast"),
        "gmail": connections.is_configured(),
        "google_calendar": connections.is_configured(),
        "google_account": bool(s.google_web_client_id),
        "web_push": bool(s.vapid_private_key),
        "smtp": s.smtp_host not in {"", "127.0.0.1", "localhost"},
        "whatsapp": bool(s.whatsapp_access_token and s.whatsapp_phone_number_id),
    }.get(key, True)


# ---- schemas ----------------------------------------------------------------------------

class TokenStats(BaseModel):
    calls: int = 0
    errors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    unpriced_calls: int = 0  # calls to models with no price set
    avg_latency_ms: int | None = None


class ServiceStats(BaseModel):
    service: str
    calls: int
    errors: int
    avg_latency_ms: int | None


class AgentActivity(BaseModel):
    tasks: int = 0
    approvals: int = 0
    alerts: int = 0


class AgentServiceRef(BaseModel):
    key: str
    label: str
    configured: bool


class AgentUsageOut(BaseModel):
    key: str
    title: str
    description: str
    phase: int | None
    max_autonomy: str | None
    capabilities: list[str]
    services: list[AgentServiceRef]
    activity: AgentActivity
    llm: TokenStats
    api: list[ServiceStats]


class ServiceOut(BaseModel):
    key: str
    label: str
    purpose: str
    pricing: str
    configured: bool
    endpoint: str | None
    used_by: list[str]
    calls: int
    errors: int
    avg_latency_ms: int | None
    last_call_at: datetime | None
    last_error_at: datetime | None


class ModelOut(BaseModel):
    model: str
    profiles: list[str]
    calls: int
    prompt_tokens: int
    completion_tokens: int
    input_per_million: float | None
    output_per_million: float | None
    cost_usd: float | None


class DayUsage(BaseModel):
    day: date
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    api_calls: int


class UsageOut(BaseModel):
    days: int
    since: datetime
    totals: TokenStats
    api_calls: int
    api_errors: int
    daily: list[DayUsage]
    agents: list[AgentUsageOut]
    services: list[ServiceOut]
    models: list[ModelOut]


class PriceIn(BaseModel):
    model: str = Field(min_length=1, max_length=120)
    input_per_million: float = Field(ge=0, le=10_000)
    output_per_million: float = Field(ge=0, le=10_000)


class PriceOut(PriceIn):
    updated_at: datetime


# ---- helpers ----------------------------------------------------------------------------

def _cost(prices: dict[str, LlmPrice], model: str | None, pt: int, ct: int) -> float | None:
    p = prices.get(model or "")
    if p is None:
        return None
    return pt / 1e6 * p.input_per_million + ct / 1e6 * p.output_per_million


def _avg(total_ms: float | None, n: int) -> int | None:
    return int(total_ms / n) if n and total_ms is not None else None


# ---- endpoints --------------------------------------------------------------------------

@router.get("/usage", response_model=UsageOut)
async def usage_report(days: int = Query(default=7, ge=1, le=90),
                       _: CurrentUser = Depends(admin_only),
                       db: AsyncSession = Depends(get_db)) -> UsageOut:
    now = utcnow()
    since = now - timedelta(days=days)
    prices = {p.model: p for p in (await db.scalars(select(LlmPrice))).all()}
    s = get_settings()
    in_window = ApiUsage.occurred_at >= since

    # Model calls by agent and model.
    llm_rows = (await db.execute(
        select(ApiUsage.agent, ApiUsage.model, ApiUsage.operation, func.count(),
               func.count().filter(ApiUsage.ok.is_(False)),
               func.coalesce(func.sum(ApiUsage.prompt_tokens), 0),
               func.coalesce(func.sum(ApiUsage.completion_tokens), 0),
               func.sum(ApiUsage.latency_ms))
        .where(in_window, ApiUsage.service == "llm")
        .group_by(ApiUsage.agent, ApiUsage.model, ApiUsage.operation))).all()
    by_agent: dict[str, TokenStats] = {}
    latency: dict[str, float] = {}
    models: dict[str, ModelOut] = {}
    totals, total_latency = TokenStats(), 0.0
    for agent, model, profile, n, errors, pt, ct, ms in llm_rows:
        cost = _cost(prices, model, pt, ct)
        for stats in (by_agent.setdefault(agent, TokenStats()), totals):
            stats.calls += n
            stats.errors += errors
            stats.prompt_tokens += pt
            stats.completion_tokens += ct
            stats.cost_usd += cost or 0.0
            stats.unpriced_calls += n if cost is None and (pt or ct) else 0
        latency[agent] = latency.get(agent, 0.0) + float(ms or 0)
        total_latency += float(ms or 0)
        key = model or "(unknown)"
        m = models.setdefault(key, ModelOut(
            model=key, profiles=[], calls=0, prompt_tokens=0, completion_tokens=0,
            input_per_million=prices[key].input_per_million if key in prices else None,
            output_per_million=prices[key].output_per_million if key in prices else None,
            cost_usd=0.0 if key in prices else None))
        m.calls += n
        m.prompt_tokens += pt
        m.completion_tokens += ct
        if profile and profile not in m.profiles:
            m.profiles.append(profile)
        if m.cost_usd is not None:
            m.cost_usd += cost or 0.0
    for agent, stats in by_agent.items():
        stats.avg_latency_ms = _avg(latency.get(agent), stats.calls)
    totals.avg_latency_ms = _avg(total_latency, totals.calls)
    # Models set up but not called yet still get a row, so a price can be set ahead.
    for profile, model in (("fast", s.llm_model_fast), ("general", s.llm_model_general)):
        if model:
            m = models.setdefault(model, ModelOut(
                model=model, profiles=[], calls=0, prompt_tokens=0, completion_tokens=0,
                input_per_million=prices[model].input_per_million if model in prices else None,
                output_per_million=prices[model].output_per_million if model in prices else None,
                cost_usd=0.0 if model in prices else None))
            if profile not in m.profiles:
                m.profiles.append(profile)

    # Every service call, by agent and by service.
    svc_rows = (await db.execute(
        select(ApiUsage.agent, ApiUsage.service, func.count(),
               func.count().filter(ApiUsage.ok.is_(False)), func.sum(ApiUsage.latency_ms))
        .where(in_window).group_by(ApiUsage.agent, ApiUsage.service))).all()
    agent_api: dict[str, list[ServiceStats]] = {}
    svc_totals: dict[str, list[float]] = {}
    for agent, service, n, errors, ms in svc_rows:
        agent_api.setdefault(agent, []).append(
            ServiceStats(service=service, calls=n, errors=errors, avg_latency_ms=_avg(ms, n)))
        t = svc_totals.setdefault(service, [0, 0, 0.0])
        t[0] += n
        t[1] += errors
        t[2] += float(ms or 0)
    last = {svc: (at, err) for svc, at, err in (await db.execute(
        select(ApiUsage.service, func.max(ApiUsage.occurred_at),
               func.max(ApiUsage.occurred_at).filter(ApiUsage.ok.is_(False)))
        .group_by(ApiUsage.service))).all()}

    # What each agent did in the window (tasks, approvals, alerts).
    activity: dict[str, AgentActivity] = {}
    for column, model, field in ((Task.source_agent, Task, "tasks"),
                                 (Approval.agent, Approval, "approvals"),
                                 (Notification.source_agent, Notification, "alerts")):
        for agent, n in (await db.execute(select(column, func.count())
                                          .where(model.created_at >= since)
                                          .group_by(column))).all():
            setattr(activity.setdefault(agent, AgentActivity()), field, n)

    def refs(key: str) -> list[AgentServiceRef]:
        return [AgentServiceRef(key=k, label=SERVICES[k]["label"], configured=_configured(k))
                for k in AGENT_SERVICES.get(key, [])]

    agents = [
        AgentUsageOut(
            key=a.name, title=a.title, description=a.description, phase=a.phase,
            max_autonomy=a.max_autonomy.value, capabilities=list(a.capabilities),
            services=refs(a.name), activity=activity.get(a.name, AgentActivity()),
            llm=by_agent.get(a.name, TokenStats()),
            api=sorted(agent_api.get(a.name, []), key=lambda x: -x.calls))
        for a in ALL_AGENTS
    ] + [
        AgentUsageOut(
            key=key, title=title, description=desc, phase=None, max_autonomy=None,
            capabilities=caps, services=refs(key), activity=activity.get(key, AgentActivity()),
            llm=by_agent.get(key, TokenStats()),
            api=sorted(agent_api.get(key, []), key=lambda x: -x.calls))
        for key, (title, desc, caps) in EXTRA_AGENTS.items()
    ]

    endpoints = {"llm": _host(s.llm_base_url), "open_meteo": "api.open-meteo.com",
                 "gmail": "gmail.googleapis.com", "google_calendar": "www.googleapis.com",
                 "google_account": "oauth2.googleapis.com", "expo_push": "exp.host",
                 "smtp": s.smtp_host if _configured("smtp") else None,
                 "whatsapp": "graph.facebook.com"}
    services = []
    for key, meta in SERVICES.items():
        n, errors, ms = svc_totals.get(key, [0, 0, 0.0])
        at, err = last.get(key, (None, None))
        services.append(ServiceOut(
            key=key, label=meta["label"], purpose=meta["purpose"], pricing=meta["pricing"],
            configured=_configured(key), endpoint=endpoints.get(key),
            used_by=[a for a, svcs in AGENT_SERVICES.items() if key in svcs],
            calls=int(n), errors=int(errors), avg_latency_ms=_avg(ms, int(n)),
            last_call_at=at, last_error_at=err))

    # Day by day.
    day = cast(ApiUsage.occurred_at, Date)
    day_rows = (await db.execute(
        select(day, ApiUsage.model, func.count().filter(ApiUsage.service == "llm"),
               func.coalesce(func.sum(ApiUsage.prompt_tokens), 0),
               func.coalesce(func.sum(ApiUsage.completion_tokens), 0),
               func.count().filter(ApiUsage.service != "llm"))
        .where(in_window).group_by(day, ApiUsage.model))).all()
    daily_map: dict[date, DayUsage] = {}
    for d, model, n_llm, pt, ct, n_api in day_rows:
        du = daily_map.setdefault(d, DayUsage(day=d, llm_calls=0, prompt_tokens=0,
                                              completion_tokens=0, cost_usd=0.0, api_calls=0))
        du.llm_calls += n_llm
        du.prompt_tokens += pt
        du.completion_tokens += ct
        du.cost_usd += _cost(prices, model, pt, ct) or 0.0
        du.api_calls += n_api
    first = since.date()
    daily = [daily_map.get(first + timedelta(days=i)) or DayUsage(
        day=first + timedelta(days=i), llm_calls=0, prompt_tokens=0, completion_tokens=0,
        cost_usd=0.0, api_calls=0) for i in range((now.date() - first).days + 1)]

    api_calls = sum(int(v[0]) for k, v in svc_totals.items() if k != "llm")
    api_errors = sum(int(v[1]) for k, v in svc_totals.items() if k != "llm")
    return UsageOut(days=days, since=since, totals=totals, api_calls=api_calls,
                    api_errors=api_errors, daily=daily, agents=agents, services=services,
                    models=sorted(models.values(), key=lambda m: -m.calls))


@router.get("/usage/prices", response_model=list[PriceOut])
async def list_prices(_: CurrentUser = Depends(admin_only),
                      db: AsyncSession = Depends(get_db)) -> list[PriceOut]:
    rows = (await db.scalars(select(LlmPrice).order_by(LlmPrice.model))).all()
    return [PriceOut(model=p.model, input_per_million=p.input_per_million,
                     output_per_million=p.output_per_million, updated_at=p.updated_at)
            for p in rows]


@router.put("/usage/prices", response_model=PriceOut)
async def set_price(body: PriceIn, current: CurrentUser = Depends(admin_only),
                    db: AsyncSession = Depends(get_db)) -> PriceOut:
    row = await db.get(LlmPrice, body.model)
    if row is None:
        row = LlmPrice(model=body.model)
        db.add(row)
    row.input_per_million = body.input_per_million
    row.output_per_million = body.output_per_million
    row.updated_at = utcnow()
    db.add(AuditLog(owner_user_id=current.user.id, actor="admin", action="admin.llm_price_set",
                    target=body.model[:120]))
    await db.commit()
    return PriceOut(model=row.model, input_per_million=row.input_per_million,
                    output_per_million=row.output_per_million, updated_at=row.updated_at)
