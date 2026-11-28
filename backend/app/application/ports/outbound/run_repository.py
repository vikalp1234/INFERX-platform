from typing import Protocol

from app.domain.inference.run_record import InferenceRunRecord


class RunRepository(Protocol):
    """Durable store of inference runs.

    Contract: ``add`` of an existing request ID raises ``DuplicateRunError``; ``list`` is
    newest first (ties by request ID); any storage failure raises
    ``PersistenceUnavailableError`` without exposing internals.
    """

    def add(self, record: InferenceRunRecord) -> None: ...

    def get(self, request_id: str) -> InferenceRunRecord | None: ...

    def list(self, limit: int, offset: int, status: str | None) -> list[InferenceRunRecord]: ...

    def count(self, status: str | None) -> int: ...

    def delete(self, request_id: str) -> bool: ...
