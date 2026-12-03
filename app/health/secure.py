"""Encrypting health free text, bound to its owner.

Uses the same AES-256-GCM key as stored integration tokens (TOKEN_ENCRYPTION_KEY, required in
production). The owner's id is the associated data, so a value copied into another user's
row can't be read. Without a key (local development only) values are kept with a `p:`
prefix so they still round-trip.
"""

import uuid

from app.core import crypto


def _bound(owner_id: uuid.UUID) -> str:
    return f"health:{owner_id}"


def seal(value: str | None, owner_id: uuid.UUID) -> str | None:
    if value is None or value == "":
        return None
    if not crypto.is_configured():
        return "p:" + value
    return crypto.encrypt(value, _bound(owner_id))


def unseal(value: str | None, owner_id: uuid.UUID) -> str | None:
    if not value:
        return None
    if value.startswith("p:"):
        return value[2:]
    try:
        return crypto.decrypt(value, _bound(owner_id))
    except (crypto.CryptoError, ValueError):
        return None
