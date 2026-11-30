from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Profile


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def is_valid_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


async def user_zone(db: AsyncSession, user_id) -> ZoneInfo:  # type: ignore[no-untyped-def]
    profile = await db.get(Profile, user_id)
    return zone(profile.timezone if profile else None)


def day_bounds(now_utc: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Start and end of the user's local 'today', in UTC."""
    local = now_utc.astimezone(tz)
    start = datetime.combine(local.date(), time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)
