"""Per-client rate limits for sensitive endpoints (sign-in, registration, codes).

A sliding window kept in process memory: enough for one API process. With several API
processes or hosts, each keeps its own counts, so put a shared limiter (for example at the
reverse proxy, or Redis) in front for production at scale. Per-account lockout for
passwords lives in app/auth/passwords.py and works across processes.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def reset() -> None:
    _hits.clear()


def check(bucket: str, key: str, limit: int, window_seconds: int,
          now: float | None = None) -> int | None:
    """Record a hit. Returns None if allowed, else seconds until the next one is allowed."""
    now = time.monotonic() if now is None else now
    hits = _hits[(bucket, key)]
    while hits and hits[0] <= now - window_seconds:
        hits.popleft()
    if len(hits) >= limit:
        return max(1, int(hits[0] + window_seconds - now) + 1)
    hits.append(now)
    if len(_hits) > 50_000:  # bound memory under abuse: drop empty and oldest keys
        for k in [k for k, v in _hits.items() if not v][:10_000]:
            del _hits[k]
    return None


def rate_limit(bucket: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    """FastAPI dependency: `dependencies=[Depends(rate_limit("login", 10, 60))]`."""

    def dependency(request: Request) -> None:
        if not get_settings().rate_limit_enabled:
            return
        retry = check(bucket, client_ip(request), limit, window_seconds)
        if retry is not None:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                "Too many attempts. Try again shortly.",
                                headers={"Retry-After": str(retry)})

    return dependency
