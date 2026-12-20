"""Cost estimate for one completed benchmark record, from a caller-supplied price."""

from collections.abc import Mapping
from dataclasses import dataclass

from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.domain.benchmarks.cost import ASSUMPTIONS, CostEstimate, estimate_cost
from app.domain.exceptions import (
    BenchmarkNotCompletedError,
    BenchmarkNotFoundError,
    InvalidBenchmarkConfigError,
)


@dataclass(frozen=True)
class CostResult:
    benchmark_id: str
    cost: CostEstimate
    estimate: bool
    assumptions: tuple[str, ...]
    environment: Mapping[str, str]


class EstimateCost:
    def __init__(self, benchmarks: BenchmarkRepository) -> None:
        self._benchmarks = benchmarks

    def execute(self, benchmark_id: str, hourly_price: float, currency: str) -> CostResult:
        record = self._benchmarks.get(benchmark_id)
        if record is None:
            raise BenchmarkNotFoundError("benchmark not found")
        if record.status != "completed":
            raise BenchmarkNotCompletedError("only a completed benchmark can be priced")
        try:
            cost = estimate_cost(record.observations, hourly_price, currency)
        except ValueError as exc:
            raise InvalidBenchmarkConfigError(str(exc)) from None
        return CostResult(benchmark_id, cost, True, ASSUMPTIONS, dict(record.environment))
