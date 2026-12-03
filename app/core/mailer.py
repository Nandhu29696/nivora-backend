"""Sending email over SMTP: notifications, the data export, and anything else that mails.

Settings come from SMTP_* or the Django-style EMAIL_* names in .env (see core/config.py).
Port 587 with STARTTLS (EMAIL_USE_TLS) or port 465 with implicit TLS (EMAIL_USE_SSL); Gmail
needs an app password, not the account password.
"""

import time
from email.message import EmailMessage

import aiosmtplib

from app.core.config import get_settings
from app.services import usage


async def send_email(msg: EmailMessage) -> None:
    """Send one message. Raises aiosmtplib.SMTPException or OSError on failure."""
    s = get_settings()
    if "From" not in msg:
        msg["From"] = s.smtp_from
    started = time.monotonic()
    ok = False
    try:
        await aiosmtplib.send(
            msg,
            hostname=s.smtp_host,
            port=s.smtp_port,
            username=s.smtp_username or None,
            password=s.smtp_password or None,
            use_tls=s.smtp_ssl,
            # aiosmtplib upgrades with STARTTLS on its own when offered; only force it when asked.
            start_tls=True if s.smtp_starttls and not s.smtp_ssl else None,
            timeout=s.smtp_timeout,
        )
        ok = True
    finally:
        # One row per email, whoever sent it. Only the server name is kept, never the message.
        await usage.record("smtp", ok=ok, operation=s.smtp_host,
                           latency_ms=int((time.monotonic() - started) * 1000))
