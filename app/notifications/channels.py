"""Delivery channels. Each returns a result instead of raising, so one failing channel
doesn't block the others."""

from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import aiosmtplib
import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import log
from app.models import Device, Notification, NotificationPreference, User
from app.notifications import whatsapp


@dataclass
class ChannelResult:
    ok: bool
    detail: str
    retry: bool = False


class Channel(Protocol):
    async def send(self, db: AsyncSession, user: User, n: Notification,
                   devices: list[Device]) -> ChannelResult: ...


class EmailChannel:
    async def send(self, db: AsyncSession, user: User, n: Notification,
                   devices: list[Device]) -> ChannelResult:
        s = get_settings()
        msg = EmailMessage()
        msg["From"] = s.smtp_from
        msg["To"] = user.email
        msg["Subject"] = n.title
        msg.set_content(f"{n.body}\n\n— Personal AI Agent")
        try:
            await aiosmtplib.send(
                msg,
                hostname=s.smtp_host,
                port=s.smtp_port,
                username=s.smtp_username or None,
                password=s.smtp_password or None,
                start_tls=s.smtp_starttls,
                timeout=10,
            )
        except (aiosmtplib.SMTPException, OSError) as exc:
            log.warning("email_send_failed", error=type(exc).__name__)
            return ChannelResult(False, f"email failed: {type(exc).__name__}", retry=True)
        return ChannelResult(True, "sent")


class PushChannel:
    """Expo push service, which delivers through FCM (Android) and APNs (iOS)."""

    async def send(self, db: AsyncSession, user: User, n: Notification,
                   devices: list[Device]) -> ChannelResult:
        if not devices:
            return ChannelResult(False, "no phone registered for push")
        s = get_settings()
        messages = [
            {"to": d.expo_push_token, "title": n.title, "body": n.body, "sound": "default",
             "data": {"notification_id": str(n.id), "agent": n.source_agent}}
            for d in devices
        ]
        headers = {"Accept": "application/json"}
        if s.expo_access_token:
            headers["Authorization"] = f"Bearer {s.expo_access_token}"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                res = await client.post(s.expo_push_url, json=messages, headers=headers)
            res.raise_for_status()
            tickets = res.json().get("data", [])
        except (httpx.HTTPError, ValueError) as exc:
            return ChannelResult(False, f"push failed: {type(exc).__name__}", retry=True)

        ok = 0
        for device, ticket in zip(devices, tickets, strict=False):
            if ticket.get("status") == "ok":
                ok += 1
            elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                # The app was uninstalled or the token rotated: stop sending to it.
                await db.execute(delete(Device).where(Device.id == device.id))
        if ok:
            return ChannelResult(True, f"sent to {ok} device(s)")
        return ChannelResult(False, "push rejected by every device")


class WhatsAppChannel:
    """Sends via an approved template, only to a number the user verified."""

    async def send(self, db: AsyncSession, user: User, n: Notification,
                   devices: list[Device]) -> ChannelResult:
        if not whatsapp.is_configured():
            return ChannelResult(False, "WhatsApp isn't set up on this server")
        prefs = await db.get(NotificationPreference, user.id)
        if prefs is None or not prefs.whatsapp_phone or prefs.whatsapp_verified_at is None:
            return ChannelResult(False, "no verified WhatsApp number")
        text = f"{n.title}: {n.body}".strip()  # template variables can't hold newlines
        try:
            await whatsapp.send_template(prefs.whatsapp_phone,
                                         get_settings().whatsapp_template_alert, text)
        except whatsapp.WhatsAppError as exc:
            return ChannelResult(False, str(exc)[:200], retry=exc.retry)
        return ChannelResult(True, "sent")


CHANNEL_IMPLS: dict[str, Channel] = {
    "push": PushChannel(),
    "email": EmailChannel(),
    "whatsapp": WhatsAppChannel(),
}
