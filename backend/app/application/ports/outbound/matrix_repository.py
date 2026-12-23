from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.application.dto.matrix import MatrixRecord


class MatrixRepository(Protocol):
    """Durable store of precision matrices (never prompt text or output ids).

    Contract: ``save`` inserts or replaces by ``matrix_id``; ``list`` is newest first;
    ``mark_interrupted`` turns every queued or running matrix into ``failed`` with error code
    ``interrupted`` and returns how many; any storage failure raises
    ``PersistenceUnavailableError`` without exposing internals.
    """

    def save(self, record: MatrixRecord) -> None: ...

    def get(self, matrix_id: str) -> MatrixRecord | None: ...

    def list(self, limit: int) -> list[MatrixRecord]: ...

    def count(self) -> int: ...

    def delete(self, matrix_id: str) -> bool: ...

    def mark_interrupted(self, finished_at: datetime) -> int: ...
