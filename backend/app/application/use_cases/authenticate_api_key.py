"""Turn a presented key into its id, or refuse it without saying why."""

import hmac
from collections.abc import Callable
from datetime import datetime

from app.application.ports.outbound.api_key_repository import ApiKeyRepository
from app.domain.access.api_key import ApiKeyState, digest_key, parse_key_id
from app.domain.exceptions import UnauthorizedApiKeyError

_NO_DIGEST = "0" * 64  # compared when the id is unknown, so both paths do the same work


class AuthenticateApiKey:
    def __init__(self, repository: ApiKeyRepository, now: Callable[[], datetime]) -> None:
        self._repository = repository
        self._now = now

    def execute(self, presented: str) -> str:
        key_id = parse_key_id(presented)
        key = None if key_id is None else self._repository.get(key_id)
        matches = hmac.compare_digest(
            digest_key(presented), _NO_DIGEST if key is None else key.digest
        )
        if key is None or not matches or key.state(self._now()) is not ApiKeyState.ACTIVE:
            raise UnauthorizedApiKeyError("API key missing or not accepted")
        return key.key_id
