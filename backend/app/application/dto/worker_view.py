from dataclasses import dataclass
from datetime import datetime
from typing import Literal

WorkerState = Literal["idle", "busy", "draining", "lost"]


@dataclass(frozen=True)
class WorkerInfo:
    """What a worker says about itself when it registers."""

    name: str
    engine: str
    engine_version: str
    model_id: str
    revision: str


@dataclass(frozen=True)
class WorkerView:
    """A worker as seen from outside. No prompt, token or address."""

    worker_id: str
    name: str
    state: WorkerState
    engine: str
    engine_version: str
    model_id: str
    revision: str
    started_at: datetime
    last_contact_age_s: float
    current_attempt_id: str | None
    jobs_completed: int
    jobs_failed: int
    last_error_code: str | None
