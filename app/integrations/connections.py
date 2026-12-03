"""Connecting, using and disconnecting Google services for a user."""

import json
import secrets
import time
import uuid
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.config import get_settings
from app.core.logging import log
from app.core.security import hash_token
from app.integrations import google
from app.models import AuditLog, Connection, EmailSyncState, OAuthState
from app.models.base import utcnow

Service = Literal["calendar", "gmail"]
STATE_TTL = timedelta(minutes=10)
PROVIDER = "google"


class NotConfigured(Exception):
    """Google client credentials or the token encryption key are missing."""


class BadReturnUrl(ValueError):
    pass


def _aad(user_id: uuid.UUID, service: str) -> str:
    return f"{user_id}:{PROVIDER}:{service}"


def is_configured() -> bool:
    s = get_settings()
    return bool(s.google_web_client_id and s.google_web_client_secret) and crypto.is_configured()


def _with_query(url: str, **params: str) -> str:
    return url + ("&" if "?" in url else "?") + urlencode(params)


async def get_connection(db: AsyncSession, user_id: uuid.UUID, service: str) -> Connection | None:
    return await db.scalar(select(Connection).where(
        Connection.owner_user_id == user_id, Connection.provider == PROVIDER,
        Connection.service == service))


async def start_connect(db: AsyncSession, user_id: uuid.UUID, service: Service,
                        return_to: str) -> str:
    if not is_configured():
        raise NotConfigured
    if not any(return_to.startswith(p) for p in get_settings().allowed_return_prefixes):
        raise BadReturnUrl("return_to is not an allowed app link")
    state = secrets.token_urlsafe(32)
    verifier, challenge = google.new_pkce()
    db.add(OAuthState(state_hash=hash_token(state), user_id=user_id, provider=PROVIDER,
                      service=service, code_verifier=verifier, return_to=return_to,
                      expires_at=utcnow() + STATE_TTL))
    await db.commit()
    return google.authorization_url(service, state, challenge)


async def finish_connect(db: AsyncSession, state: str, code: str | None,
                         error: str | None) -> str | None:
    """Handle Google's redirect. Returns the app link to send the browser to, or None."""
    now = utcnow()
    pending = await db.scalar(
        select(OAuthState).where(OAuthState.state_hash == hash_token(state)).with_for_update())
    if pending is None or pending.used_at is not None or pending.expires_at <= now:
        return None
    pending.used_at = now  # single use, whatever happens next
    await db.commit()

    back = pending.return_to
    if error:
        log.info("google_connect_failed", service=pending.service, reason=f"google:{error}")
    if error == "access_denied":
        return _with_query(back, status="error", reason="access_denied",
                           service=pending.service)
    if error or not code:
        return _with_query(back, status="cancelled", service=pending.service)
    try:
        tokens = await google.exchange_code(code, pending.code_verifier, time.time())
    except (google.GoogleError, httpx.HTTPError) as exc:
        log.warning("google_connect_failed", service=pending.service, reason="exchange_failed",
                    detail=str(exc)[:120])
        return _with_query(back, status="error", reason="exchange_failed",
                           service=pending.service)

    if not set(google.SCOPES[pending.service]) <= set(tokens.scopes):
        # The user unticked the permission on Google's screen.
        log.info("google_connect_failed", service=pending.service,
                 reason="permission_not_granted",
                 missing=sorted(set(google.SCOPES[pending.service]) - set(tokens.scopes)))
        await _safe_revoke(tokens.refresh_token or tokens.access_token)
        return _with_query(back, status="error", reason="permission_not_granted",
                           service=pending.service)
    if not tokens.refresh_token:
        log.info("google_connect_failed", service=pending.service, reason="no_refresh_token")
        return _with_query(back, status="error", reason="no_refresh_token",
                           service=pending.service)
    try:
        connected_email = await google.account_email(tokens.access_token)
    except (google.GoogleError, httpx.HTTPError) as exc:
        log.warning("google_connect_failed", service=pending.service,
                    reason="account_unavailable", detail=str(exc)[:120])
        await _safe_revoke(tokens.refresh_token or tokens.access_token)
        return _with_query(back, status="error", reason="account_unavailable",
                           service=pending.service)

    blob = json.dumps({"access_token": tokens.access_token, "expires_at": tokens.expires_at,
                       "refresh_token": tokens.refresh_token})
    conn = await get_connection(db, pending.user_id, pending.service)
    if conn is None:
        conn = Connection(owner_user_id=pending.user_id, provider=PROVIDER,
                          service=pending.service, token_ciphertext="")
        db.add(conn)
    conn.token_ciphertext = crypto.encrypt(blob, _aad(pending.user_id, pending.service))
    conn.token_key_version = crypto.KEY_VERSION
    conn.granted_scopes = tokens.scopes
    conn.connected_email = connected_email
    conn.status = "active"
    conn.last_error = None
    conn.connected_at = now
    await db.flush()
    if pending.service == "gmail":
        await _reset_gmail_sync(db, conn.id)
    db.add(AuditLog(owner_user_id=pending.user_id, actor="user", action="integration.connected",
                    target=f"{PROVIDER}:{pending.service}"))
    await db.commit()
    return _with_query(back, status="connected", service=pending.service)


async def _reset_gmail_sync(db: AsyncSession, connection_id: uuid.UUID) -> None:
    state = await db.get(EmailSyncState, connection_id)
    if state is None:
        db.add(EmailSyncState(connection_id=connection_id))
    else:
        state.history_id = None  # next worker tick does a full sync


async def get_access_token(db: AsyncSession, conn: Connection, force_refresh: bool = False) -> str:
    aad = _aad(conn.owner_user_id, conn.service)
    blob = json.loads(crypto.decrypt(conn.token_ciphertext, aad))
    if not force_refresh and blob["expires_at"] > time.time():
        return blob["access_token"]
    try:
        tokens = await google.refresh(blob["refresh_token"], time.time())
    except google.GoogleError as exc:
        if exc.reauth:
            conn.status = "needs_reauth"
            conn.last_error = str(exc)
            await db.commit()
        raise
    blob.update(access_token=tokens.access_token, expires_at=tokens.expires_at,
                refresh_token=tokens.refresh_token)
    conn.token_ciphertext = crypto.encrypt(json.dumps(blob), aad)
    await db.commit()
    return tokens.access_token


CalendarStatus = Literal["not_configured", "not_connected", "connected", "needs_reauth", "error"]


async def todays_events(db: AsyncSession, user_id: uuid.UUID, start: datetime,
                        end: datetime) -> tuple[CalendarStatus, list[google.CalendarEvent]]:
    conn = await get_connection(db, user_id, "calendar")
    if conn is None:
        return ("not_connected" if is_configured() else "not_configured"), []
    if conn.status == "needs_reauth":
        return "needs_reauth", []
    try:
        try:
            events = await google.list_events(await get_access_token(db, conn), start, end)
        except google.GoogleError as exc:
            if not exc.stale_token:
                raise
            events = await google.list_events(await get_access_token(db, conn, True), start, end)
    except google.GoogleError as exc:
        if exc.reauth:
            conn.status = "needs_reauth"
            conn.last_error = str(exc)
            await db.commit()
            return "needs_reauth", []
        conn.last_error = str(exc)
        await db.commit()
        return "error", []
    except (httpx.HTTPError, crypto.CryptoError):
        return "error", []
    conn.last_used_at = utcnow()
    conn.last_error = None
    await db.commit()
    return "connected", events


async def _safe_revoke(token: str | None) -> None:
    if not token:
        return
    try:
        await google.revoke(token)
    except httpx.HTTPError:
        pass  # best effort; the token is deleted on our side either way


async def disconnect(db: AsyncSession, user_id: uuid.UUID, service: str) -> bool:
    conn = await get_connection(db, user_id, service)
    if conn is None:
        return False
    try:
        blob = json.loads(crypto.decrypt(conn.token_ciphertext, _aad(user_id, service)))
        await _safe_revoke(blob.get("refresh_token"))
    except crypto.CryptoError:
        pass
    await db.delete(conn)
    db.add(AuditLog(owner_user_id=user_id, actor="user", action="integration.disconnected",
                    target=f"{PROVIDER}:{service}"))
    await db.commit()
    return True
