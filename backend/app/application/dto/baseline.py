from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Baseline:
    """A name for one benchmark record, used as the reference in regression checks."""

    name: str
    benchmark_id: str
    created_at: datetime
