"""Create, list and revoke API keys. Used by the server-side command, never by a route."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from app.application.ports.outbound.api_key_repository import ApiKeyRepository
from app.domain.access.api_key import (
    ApiKey,
    ApiKeyState,
    digest_key,
    format_key,
    validate_name,
)
from app.domain.exceptions import ApiKeyNotFoundError, InvalidApiKeyError


class ManageApiKeys:
    def __init__(self, repository: ApiKeyRepository, now: Callable[[], datetime]) -> None:
        self._repository = repository
        self._now = now

    def create(self, name: str, expires_days: int | None = None) -> tuple[ApiKey, str]:
        """Store a new key and return it with its text, which exists only in this return value."""
        cleaned = validate_name(name)
        created = self._now()
        expires = None
        if expires_days is not None:
            try:
                if expires_days < 1:
                    raise InvalidApiKeyError("expires-days must be a positive whole number")
                expires = created + timedelta(days=expires_days)
            except OverflowError as exc:
                raise InvalidApiKeyError("expires-days is too large") from exc
        key_id = secrets.token_hex(4)
        while self._repository.get(key_id) is not None:
            key_id = secrets.token_hex(4)
        presented = format_key(key_id, secrets.token_urlsafe(32))
        key = ApiKey(key_id, cleaned, digest_key(presented), created, expires)
        self._repository.add(key)
        return key, presented

    def list(self) -> list[tuple[ApiKey, ApiKeyState]]:
        now = self._now()
        return [(key, key.state(now)) for key in self._repository.list()]

    def revoke(self, key_id: str) -> None:
        if not self._repository.revoke(key_id, self._now()):
            raise ApiKeyNotFoundError("no API key has that id")

    def count_active(self) -> int:
        return self._repository.count_active(self._now())
