from dataclasses import dataclass
from datetime import datetime
from typing import Literal

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ACTIVE_STATUSES: tuple[JobStatus, ...] = ("queued", "running")


@dataclass(frozen=True)
class JobView:
    """A benchmark job as seen from outside. Holds counts, label and IDs only: never prompt text."""

    job_id: str
    status: JobStatus
    created_at: datetime
    label: str | None
    completed_runs: int  # measured runs finished so far
    total_runs: int  # measured runs requested
    benchmark_id: str | None
    error_code: str | None
    attempts: int = 0  # worker attempts started so far (0 for in-process jobs)
    finished_at: datetime | None = None
