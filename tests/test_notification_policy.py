from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from app.notifications.policy import choose_channels, delivery_time, in_quiet_hours

ALL_ON = {"push": True, "email": True, "whatsapp": True}


def test_task_reminders_default_to_push_and_email() -> None:
    assert choose_channels("task", {}, ALL_ON) == ["push", "email"]


def test_user_routing_and_disabled_channels() -> None:
    routing = {"task": ["whatsapp", "push"]}
    assert choose_channels("task", routing, ALL_ON) == ["whatsapp", "push"]
    assert choose_channels("task", routing, {"push": True}) == ["push"]
    assert choose_channels("task", {}, {}) == []


def test_unknown_channel_names_are_ignored() -> None:
    assert choose_channels("task", {"task": ["sms", "email"]}, ALL_ON) == ["email"]


def test_quiet_hours_across_midnight() -> None:
    start, end = time(22, 0), time(7, 0)
    assert in_quiet_hours(time(23, 30), start, end)
    assert in_quiet_hours(time(6, 59), start, end)
    assert not in_quiet_hours(time(7, 0), start, end)
    assert not in_quiet_hours(time(12, 0), start, end)


def test_quiet_hours_same_day_and_disabled_window() -> None:
    assert in_quiet_hours(time(13, 0), time(12, 0), time(14, 0))
    assert not in_quiet_hours(time(15, 0), time(12, 0), time(14, 0))
    assert not in_quiet_hours(time(3, 0), time(8, 0), time(8, 0))


def test_held_until_end_of_quiet_hours_in_user_zone() -> None:
    london = ZoneInfo("Europe/London")
    # 23:30 in London (winter, UTC+0) -> held until 07:00 next morning.
    now = datetime(2026, 12, 1, 23, 30, tzinfo=UTC)
    when, held = delivery_time(now, london, True, time(22, 0), time(7, 0))
    assert held
    assert when == datetime(2026, 12, 2, 7, 0, tzinfo=UTC)


def test_early_morning_is_released_same_day() -> None:
    kolkata = ZoneInfo("Asia/Kolkata")  # UTC+5:30
    now = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)  # 05:30 local
    when, held = delivery_time(now, kolkata, True, time(22, 0), time(7, 0))
    assert held
    assert when == datetime(2026, 12, 1, 1, 30, tzinfo=UTC)  # 07:00 local


def test_daytime_and_urgent_go_now() -> None:
    tz = ZoneInfo("Europe/London")
    noon = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert delivery_time(noon, tz, True, time(22, 0), time(7, 0)) == (noon, False)
    night = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    assert delivery_time(night, tz, True, time(22, 0), time(7, 0), urgent=True) == (night, False)
    assert delivery_time(night, tz, False, time(22, 0), time(7, 0)) == (night, False)
