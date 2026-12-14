from dataclasses import dataclass


@dataclass(frozen=True)
class ExperimentTag:
    """Identifies the experiment point a benchmark record belongs to."""

    experiment_id: str
    run_id: str
    point_index: int
    point_label: str
    kv_cache_estimate_bytes: int | None  # derived from model config; None for repeat points
