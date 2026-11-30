from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.auth.errors import AuthError


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str
    email_verified: bool
    name: str | None
    picture: str | None


def _verify_sync(raw: str, audience: str) -> dict:
    # Checks the signature against Google's keys plus iss, aud and exp.
    return id_token.verify_oauth2_token(raw, google_requests.Request(), audience)


async def verify_google_id_token(raw: str, audience: str) -> GoogleIdentity:
    if not audience:
        raise AuthError("Google sign-in is not configured on the server")
    try:
        claims = await run_in_threadpool(_verify_sync, raw, audience)
    except ValueError as exc:
        raise AuthError("Google token is invalid or expired") from exc
    if not claims.get("email_verified"):
        raise AuthError("Google account email is not verified")
    return GoogleIdentity(
        subject=claims["sub"],
        email=claims["email"],
        email_verified=True,
        name=claims.get("name"),
        picture=claims.get("picture"),
    )
