from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.application.dto.benchmark_job import JobView


class BenchmarkJobRepository(Protocol):
    """Durable store of benchmark job status (never prompt text).

    Contract: ``list`` is newest first; ``mark_interrupted`` turns every queued or running
    job into ``failed`` with error code ``interrupted`` and returns how many; any storage
    failure raises ``PersistenceUnavailableError`` without exposing internals.
    """

    def add(self, job: JobView) -> None: ...

    def update(self, job: JobView) -> None: ...

    def get(self, job_id: str) -> JobView | None: ...

    def list(self, limit: int) -> list[JobView]: ...

    def mark_interrupted(self, finished_at: datetime) -> int: ...
