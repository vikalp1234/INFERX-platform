from __future__ import annotations

from app.domain.evaluation.record import EvaluationRecord
from app.domain.exceptions import DuplicateRunError


class InMemoryEvaluationRepository:
    def __init__(self) -> None:
        self._rows: dict[str, EvaluationRecord] = {}

    def add(self, record: EvaluationRecord) -> None:
        if record.evaluation_id in self._rows:
            raise DuplicateRunError("evaluation already exists")
        self._rows[record.evaluation_id] = record

    def get(self, evaluation_id: str) -> EvaluationRecord | None:
        return self._rows.get(evaluation_id)

    def list(self, limit: int, offset: int) -> list[EvaluationRecord]:
        rows = sorted(
            self._rows.values(), key=lambda r: (-r.created_at.timestamp(), r.evaluation_id)
        )
        return rows[offset : offset + limit]

    def count(self) -> int:
        return len(self._rows)
