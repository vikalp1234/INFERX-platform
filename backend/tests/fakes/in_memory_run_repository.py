from app.domain.exceptions import DuplicateRunError
from app.domain.inference.run_record import InferenceRunRecord


class InMemoryRunRepository:
    def __init__(self) -> None:
        self._rows: dict[str, InferenceRunRecord] = {}

    def add(self, record: InferenceRunRecord) -> None:
        if record.request_id in self._rows:
            raise DuplicateRunError("run already exists")
        self._rows[record.request_id] = record

    def get(self, request_id: str) -> InferenceRunRecord | None:
        return self._rows.get(request_id)

    def _filtered(self, status: str | None) -> list[InferenceRunRecord]:
        rows = [r for r in self._rows.values() if status is None or r.status == status]
        return sorted(rows, key=lambda r: (-r.created_at.timestamp(), r.request_id))

    def list(self, limit: int, offset: int, status: str | None) -> list[InferenceRunRecord]:
        return self._filtered(status)[offset : offset + limit]

    def count(self, status: str | None) -> int:
        return len(self._filtered(status))

    def delete(self, request_id: str) -> bool:
        return self._rows.pop(request_id, None) is not None
