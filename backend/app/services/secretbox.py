"""Encryption at rest for secrets Kapaat stores in its database (e.g. the AI provider's API key).

Values are sealed with Fernet (AES-128-CBC + HMAC-SHA256) under a key derived from SECRET_KEY,
so a database dump or backup holds only ciphertext. The flip side: changing SECRET_KEY makes
stored secrets unreadable, and they have to be entered again.
"""

import base64
import hashlib
import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings

log = logging.getLogger("kapaat.secrets")

PREFIX = "enc:v1:"
_CONTEXT = b"kapaat/secretbox/v1"  # keeps this key separate from other uses of SECRET_KEY


class Unreadable(Exception):
    """Stored with a different SECRET_KEY (or corrupted)."""


@lru_cache(maxsize=4)
def _fernet(secret_key: str) -> Fernet:
    digest = hashlib.sha256(_CONTEXT + b"\0" + secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _box() -> Fernet:
    return _fernet(get_settings().secret_key)


def seal(plain: str) -> str:
    return PREFIX + _box().encrypt(plain.encode()).decode() if plain else ""


def is_sealed(value: str) -> bool:
    return value.startswith(PREFIX)


def unseal(value: str) -> str:
    if not value:
        return ""
    if not is_sealed(value):
        raise Unreadable("not a sealed value")
    try:
        return _box().decrypt(value[len(PREFIX) :].encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise Unreadable("sealed with a different SECRET_KEY") from exc
