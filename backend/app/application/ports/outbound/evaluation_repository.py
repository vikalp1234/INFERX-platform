from __future__ import annotations

from typing import Protocol

from app.domain.evaluation.record import EvaluationRecord


class EvaluationRepository(Protocol):
    """Durable store of evaluation records (scores, counts, timings and hashes only).

    Contract: ``add`` of an existing ID raises ``DuplicateRunError``; ``list`` is newest first
    (ties by ID); any storage failure raises ``PersistenceUnavailableError`` without exposing
    internals.
    """

    def add(self, record: EvaluationRecord) -> None: ...

    def get(self, evaluation_id: str) -> EvaluationRecord | None: ...

    def list(self, limit: int, offset: int) -> list[EvaluationRecord]: ...

    def count(self) -> int: ...
