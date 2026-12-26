from dataclasses import dataclass, field

from app.application.dto.experiment_tag import ExperimentTag
from app.domain.inference.generation import GenerationConfig


@dataclass(frozen=True)
class BenchmarkTask:
    """One benchmark to measure. The prompt lives in memory only and is hidden from ``repr``."""

    prompt: str = field(repr=False)
    config: GenerationConfig
    warmup_runs: int
    measured_runs: int
    label: str | None
    tag: ExperimentTag | None = None
    request_id: str | None = None
    # None: measure in the server's configured precision; a name: load exactly that one.
    precision: str | None = None
    capture_output: bool = False  # report the output token ids (in memory only) via on_output
