from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.domain.access.api_key import ApiKey


class ApiKeyRepository(Protocol):
    """Durable store of API keys (digests only; the key itself never reaches it).

    Contract: ``list`` is newest first (ties by id); ``revoke`` returns False for an unknown id
    and keeps the first revocation time; any storage failure raises
    ``PersistenceUnavailableError`` without exposing internals.
    """

    def add(self, key: ApiKey) -> None: ...

    def get(self, key_id: str) -> ApiKey | None: ...

    def list(self) -> list[ApiKey]: ...

    def revoke(self, key_id: str, at: datetime) -> bool: ...

    def count_active(self, now: datetime) -> int: ...
