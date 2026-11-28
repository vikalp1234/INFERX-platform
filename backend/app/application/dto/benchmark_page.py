from dataclasses import dataclass

from app.domain.benchmarks.benchmark import BenchmarkRecord


@dataclass(frozen=True)
class BenchmarkPage:
    items: list[BenchmarkRecord]
    total: int
