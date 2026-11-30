"""AES-256-GCM encryption for stored third-party tokens.

The associated data binds each ciphertext to its owner and service, so a ciphertext copied
into another user's row fails to decrypt. The version prefix allows key rotation.
"""

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

KEY_VERSION = 1


class CryptoError(Exception):
    pass


def _key() -> bytes:
    raw = get_settings().token_encryption_key
    if not raw:
        raise CryptoError("TOKEN_ENCRYPTION_KEY is not set")
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError as exc:
        raise CryptoError("TOKEN_ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise CryptoError("TOKEN_ENCRYPTION_KEY must decode to 32 bytes")
    return key


def is_configured() -> bool:
    try:
        _key()
    except CryptoError:
        return False
    return True


def encrypt(plaintext: str, associated: str) -> str:
    nonce = os.urandom(12)
    sealed = AESGCM(_key()).encrypt(nonce, plaintext.encode(), associated.encode())
    return f"v{KEY_VERSION}:" + base64.urlsafe_b64encode(nonce + sealed).decode()


def decrypt(token: str, associated: str) -> str:
    version, _, body = token.partition(":")
    if version != f"v{KEY_VERSION}":
        raise CryptoError("Unknown key version")
    data = base64.urlsafe_b64decode(body)
    try:
        return AESGCM(_key()).decrypt(data[:12], data[12:], associated.encode()).decode()
    except InvalidTag as exc:
        raise CryptoError("Token could not be decrypted") from exc
