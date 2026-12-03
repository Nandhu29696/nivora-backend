"""Request IDs, access logs, security headers and a safe error response.

Access logs carry method, path (never the query string, which can hold OAuth codes),
status and duration. Unhandled errors are logged with the request ID and the client gets
a generic message with that ID, never a stack trace.
"""

import time
import uuid
from datetime import timedelta

import structlog
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.logging import log
from app.models import RequestLog
from app.models.base import utcnow
from app.services import usage

_API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
_SLOW_REQUEST_MS = 2_000
_REQUEST_LOG_RETENTION_DAYS = 30
_REQUEST_LOG_PRUNE_INTERVAL_SECONDS = 6 * 60 * 60
_last_request_log_prune = 0.0


async def _persist_request_log(
    session_factory: async_sessionmaker,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: int,
) -> None:
    global _last_request_log_prune
    async with session_factory() as db:
        now = utcnow()
        prune_due = (
            time.monotonic() - _last_request_log_prune >= _REQUEST_LOG_PRUNE_INTERVAL_SECONDS
        )
        if prune_due:
            await db.execute(delete(RequestLog).where(
                RequestLog.occurred_at < now - timedelta(days=_REQUEST_LOG_RETENTION_DAYS)))
        db.add(RequestLog(
            request_id=request_id,
            method=method,
            path=path[:255],
            status_code=status_code,
            duration_ms=duration_ms,
            occurred_at=now,
        ))
        await db.commit()
        if prune_due:
            _last_request_log_prune = time.monotonic()


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 8 <= len(incoming) <= 64 and incoming.isascii() \
            and incoming.replace("-", "").isalnum() else uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=request_id)
        usage.set_agent(usage.agent_for_path(request.url.path))
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled_error", method=request.method, path=request.url.path)
            response = JSONResponse(
                {"detail": "Something went wrong. Try again.", "request_id": request_id},
                status_code=500)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")

        response.headers["X-Request-ID"] = request_id
        for name, value in _API_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            if not response.headers.get("content-type", "").startswith("text/html"):
                response.headers.setdefault(
                    "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if get_settings().app_env in {"staging", "production"}:
            response.headers.setdefault("Strict-Transport-Security",
                                        "max-age=31536000; includeSubDomains")
        duration_ms = int((time.monotonic() - started) * 1000)
        if request.url.path not in {"/health", "/health/db"}:
            log.info("request", method=request.method, path=request.url.path,
                     status=response.status_code, request_id=request_id,
                     ms=duration_ms)
        session_factory = getattr(request.app.state, "telemetry_session_factory", None)
        if session_factory and request.url.path.startswith("/api/") and (
            response.status_code >= 400 or duration_ms >= _SLOW_REQUEST_MS
        ):
            try:
                await _persist_request_log(
                    session_factory, request_id, request.method, request.url.path,
                    response.status_code, duration_ms)
            except Exception:  # noqa: BLE001
                log.exception("request_log_persist_failed", request_id=request_id)
        return response
