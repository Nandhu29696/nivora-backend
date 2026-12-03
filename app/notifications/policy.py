"""Pure decision logic for the Notification Agent: which channels, and when."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

CHANNELS = ("push", "email", "whatsapp")

# Defaults when the user hasn't chosen. Task reminders go by push and email.
DEFAULT_ROUTING: dict[str, list[str]] = {
    "task": ["push", "email"],
    "notification": ["push"],
    "weather": ["push"],
    "email": ["push"],
    "news": ["email"],
    "travel": ["push"],
    "health": ["push"],
    "brief": ["push", "email"],
}


def choose_channels(
    agent: str,
    routing: dict[str, list[str]],
    enabled: dict[str, bool],
) -> list[str]:
    wanted = routing.get(agent) or DEFAULT_ROUTING.get(agent, ["push"])
    return [c for c in wanted if c in CHANNELS and enabled.get(c, False)]


def in_quiet_hours(local: time, start: time, end: time) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end  # window crosses midnight, e.g. 22:00–07:00


def delivery_time(
    now_utc: datetime,
    tz: ZoneInfo,
    quiet_enabled: bool,
    start: time,
    end: time,
    urgent: bool = False,
) -> tuple[datetime, bool]:
    """When to deliver, and whether it is being held for quiet hours."""
    if urgent or not quiet_enabled:
        return now_utc, False
    local = now_utc.astimezone(tz)
    if not in_quiet_hours(local.time(), start, end):
        return now_utc, False
    release = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if release <= local:
        release += timedelta(days=1)
    return release.astimezone(UTC), True
