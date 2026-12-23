from dataclasses import replace
from datetime import datetime

from app.application.dto.matrix import MatrixRecord
from app.domain.exceptions import PersistenceUnavailableError


class InMemoryMatrixRepository:
    """Test double with the same contract as the SQLAlchemy repository."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self._rows: dict[str, MatrixRecord] = {}

    def _check(self) -> None:
        if self.fail:
            raise PersistenceUnavailableError("matrix store unavailable")

    def save(self, record: MatrixRecord) -> None:
        self._check()
        self._rows[record.matrix_id] = record

    def get(self, matrix_id: str) -> MatrixRecord | None:
        self._check()
        return self._rows.get(matrix_id)

    def list(self, limit: int) -> list[MatrixRecord]:
        self._check()
        ordered = sorted(self._rows.values(), key=lambda m: m.matrix_id, reverse=True)
        return sorted(ordered, key=lambda m: m.created_at, reverse=True)[:limit]

    def count(self) -> int:
        self._check()
        return len(self._rows)

    def delete(self, matrix_id: str) -> bool:
        self._check()
        return self._rows.pop(matrix_id, None) is not None

    def mark_interrupted(self, finished_at: datetime) -> int:
        self._check()
        n = 0
        for key, row in list(self._rows.items()):
            if row.status in ("queued", "running"):
                self._rows[key] = replace(
                    row, status="failed", error_code="interrupted", finished_at=finished_at
                )
                n += 1
        return n
