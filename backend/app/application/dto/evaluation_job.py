from dataclasses import dataclass
from datetime import datetime

from app.application.dto.benchmark_job import JobStatus


@dataclass(frozen=True)
class EvaluationJobView:
    """An evaluation job as seen from outside. Counts, label and IDs only: never any text."""

    job_id: str
    status: JobStatus
    created_at: datetime
    label: str | None
    completed_items: int
    total_items: int
    evaluation_id: str | None
    error_code: str | None
