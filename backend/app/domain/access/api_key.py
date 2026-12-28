"""An API key as stored: never the key itself, only its SHA-256.

A key is ``ifx_<id>_<secret>``. The id is public and finds the row; the secret is 256 random
bits, so a fast hash is enough (it is not a password).
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.exceptions import InvalidApiKeyError

PREFIX = "ifx"
MAX_NAME_CHARS = 64
_KEY = re.compile(r"ifx_([0-9a-f]{8})_[A-Za-z0-9_-]+")


class ApiKeyState(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"


@dataclass(frozen=True)
class ApiKey:
    key_id: str
    name: str
    digest: str
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    def state(self, now: datetime) -> ApiKeyState:
        if self.revoked_at is not None:
            return ApiKeyState.REVOKED
        if self.expires_at is not None and now >= self.expires_at:
            return ApiKeyState.EXPIRED
        return ApiKeyState.ACTIVE


def format_key(key_id: str, secret: str) -> str:
    return f"{PREFIX}_{key_id}_{secret}"


def parse_key_id(presented: str) -> str | None:
    match = _KEY.fullmatch(presented)
    return None if match is None else match.group(1)


def digest_key(presented: str) -> str:
    return hashlib.sha256(presented.encode()).hexdigest()


def validate_name(name: str) -> str:
    cleaned = name.strip()
    if not 1 <= len(cleaned) <= MAX_NAME_CHARS or not cleaned.isprintable():
        raise InvalidApiKeyError(f"name must be 1 to {MAX_NAME_CHARS} printable characters")
    return cleaned
