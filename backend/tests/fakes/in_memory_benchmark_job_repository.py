from dataclasses import replace
from datetime import datetime

from app.application.dto.benchmark_job import JobView
from app.domain.exceptions import DuplicateRunError, PersistenceUnavailableError


class InMemoryBenchmarkJobRepository:
    """Test double with the same contract as the SQLAlchemy repository."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self._rows: dict[str, JobView] = {}

    def _check(self) -> None:
        if self.fail:
            raise PersistenceUnavailableError("benchmark job store unavailable")

    def add(self, job: JobView) -> None:
        self._check()
        if job.job_id in self._rows:
            raise DuplicateRunError("benchmark job already exists")
        self._rows[job.job_id] = job

    def update(self, job: JobView) -> None:
        self._check()
        self._rows[job.job_id] = job

    def get(self, job_id: str) -> JobView | None:
        self._check()
        return self._rows.get(job_id)

    def list(self, limit: int) -> list[JobView]:
        self._check()
        rows = sorted(self._rows.values(), key=lambda j: (j.created_at, j.job_id), reverse=True)
        return rows[:limit]

    def mark_interrupted(self, finished_at: datetime) -> int:
        self._check()
        count = 0
        for job_id, job in list(self._rows.items()):
            if job.status in ("queued", "running"):
                self._rows[job_id] = replace(
                    job, status="failed", error_code="interrupted", finished_at=finished_at
                )
                count += 1
        return count
