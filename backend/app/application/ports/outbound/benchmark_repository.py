from __future__ import annotations

from typing import Protocol

from app.domain.benchmarks.benchmark import BenchmarkRecord


class BenchmarkRepository(Protocol):
    """Durable store of benchmark records.

    Contract: ``add`` of an existing ID raises ``DuplicateRunError``; ``list`` is newest
    first (ties by ID); any storage failure raises ``PersistenceUnavailableError`` without
    exposing internals.
    """

    def add(self, record: BenchmarkRecord) -> None: ...

    def get(self, benchmark_id: str) -> BenchmarkRecord | None: ...

    def list(self, limit: int, offset: int) -> list[BenchmarkRecord]: ...

    def count(self) -> int: ...

    def delete(self, benchmark_id: str) -> bool: ...

    def list_for_run(self, experiment_run_id: str) -> list[BenchmarkRecord]:
        """Point records of one experiment run, ordered by ``point_index``."""
        ...

    def delete_for_experiment(self, experiment_id: str) -> int:
        """Delete every point record of an experiment; ordinary benchmarks are untouched."""
        ...
