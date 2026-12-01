from dataclasses import dataclass
from datetime import datetime
from typing import Literal

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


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
