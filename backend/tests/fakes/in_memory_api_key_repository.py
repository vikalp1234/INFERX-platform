from dataclasses import replace
from datetime import datetime

from app.domain.access.api_key import ApiKey, ApiKeyState
from app.domain.exceptions import PersistenceUnavailableError


class InMemoryApiKeyRepository:
    """Test double with the same contract as the SQLAlchemy repository."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.rows: dict[str, ApiKey] = {}

    def _check(self) -> None:
        if self.fail:
            raise PersistenceUnavailableError("key store unavailable")

    def add(self, key: ApiKey) -> None:
        self._check()
        self.rows[key.key_id] = key

    def get(self, key_id: str) -> ApiKey | None:
        self._check()
        return self.rows.get(key_id)

    def list(self) -> list[ApiKey]:
        self._check()
        ordered = sorted(self.rows.values(), key=lambda k: k.key_id)
        return sorted(ordered, key=lambda k: k.created_at, reverse=True)

    def revoke(self, key_id: str, at: datetime) -> bool:
        self._check()
        key = self.rows.get(key_id)
        if key is None:
            return False
        if key.revoked_at is None:
            self.rows[key_id] = replace(key, revoked_at=at)
        return True

    def count_active(self, now: datetime) -> int:
        self._check()
        return sum(k.state(now) is ApiKeyState.ACTIVE for k in self.rows.values())
