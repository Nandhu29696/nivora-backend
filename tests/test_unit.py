import uuid

import pytest

from app.agents.specialists import ALL_AGENTS
from app.agents.supervisor import Supervisor
from app.core.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_token,
    new_refresh_token,
)


def test_access_token_round_trip() -> None:
    user_id, session_id = uuid.uuid4(), uuid.uuid4()
    token, expires_in = create_access_token(user_id, session_id)
    claims = decode_access_token(token)
    assert claims["sub"] == str(user_id)
    assert claims["sid"] == str(session_id)
    assert expires_in == 15 * 60


def test_tampered_token_is_rejected() -> None:
    token, _ = create_access_token(uuid.uuid4(), uuid.uuid4())
    with pytest.raises(TokenError):
        decode_access_token(token[:-2] + ("AA" if not token.endswith("AA") else "BB"))


def test_refresh_tokens_are_random_and_hashed() -> None:
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b
    assert hash_token(a) == hash_token(a)
    assert len(hash_token(a)) == 64 and a not in hash_token(a)


def test_exactly_seven_agents_with_unique_names() -> None:
    names = [a.name for a in ALL_AGENTS]
    assert names == ["task", "notification", "weather", "email", "news", "travel", "health"]


def test_agents_never_exceed_their_autonomy() -> None:
    by_name = {a.name: a.info() for a in ALL_AGENTS}
    assert by_name["email"].max_autonomy == "L2"  # drafts only, sending is L3
    assert by_name["travel"].max_autonomy == "L2"  # adds tasks on approval; never L3
    assert by_name["weather"].max_autonomy == "L0"
    assert by_name["health"].max_autonomy == "L1"  # reminders only; never changes a dose


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Will it rain before my dentist appointment?", ["weather"]),
        ("Summarise my inbox and add a task for Sam's slides", ["task", "email"]),
        ("Plan a trip to Lisbon", ["travel"]),
        ("What's in the news today?", ["news"]),
        ("How much water did I drink and did I take my pill?", ["health"]),
    ],
)
def test_supervisor_routing(text: str, expected: list[str]) -> None:
    assert Supervisor().route(text) == expected


def test_google_scope_spellings_count_the_same() -> None:
    from app.integrations import google

    granted = google.normalize_scopes([
        "openid", "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.compose"])
    assert set(google.SCOPES["gmail"]) <= set(granted)
