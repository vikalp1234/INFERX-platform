from app.application.dto.benchmark_page import BenchmarkPage
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.exceptions import BenchmarkNotFoundError


class BenchmarkHistory:
    def __init__(self, repository: BenchmarkRepository) -> None:
        self._repository = repository

    def list(self, limit: int, offset: int) -> BenchmarkPage:
        return BenchmarkPage(
            items=self._repository.list(limit, offset), total=self._repository.count()
        )

    def get(self, benchmark_id: str) -> BenchmarkRecord:
        record = self._repository.get(benchmark_id)
        if record is None:
            raise BenchmarkNotFoundError("benchmark not found")
        return record

    def delete(self, benchmark_id: str) -> None:
        if not self._repository.delete(benchmark_id):
            raise BenchmarkNotFoundError("benchmark not found")
