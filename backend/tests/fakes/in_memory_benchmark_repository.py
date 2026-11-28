from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.exceptions import DuplicateRunError


class InMemoryBenchmarkRepository:
    def __init__(self) -> None:
        self._rows: dict[str, BenchmarkRecord] = {}

    def add(self, record: BenchmarkRecord) -> None:
        if record.benchmark_id in self._rows:
            raise DuplicateRunError("benchmark already exists")
        self._rows[record.benchmark_id] = record

    def get(self, benchmark_id: str) -> BenchmarkRecord | None:
        return self._rows.get(benchmark_id)

    def list(self, limit: int, offset: int) -> list[BenchmarkRecord]:
        rows = sorted(
            self._rows.values(), key=lambda r: (-r.created_at.timestamp(), r.benchmark_id)
        )
        return rows[offset : offset + limit]

    def count(self) -> int:
        return len(self._rows)

    def delete(self, benchmark_id: str) -> bool:
        return self._rows.pop(benchmark_id, None) is not None
