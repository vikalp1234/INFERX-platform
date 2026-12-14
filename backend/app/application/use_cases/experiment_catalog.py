"""Create, read and delete experiment definitions.

Prompt text is hashed and discarded at creation; reruns must supply text with the same hash.
"""

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.application.dto.limits import InputLimits
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.experiment_repository import ExperimentRepository
from app.application.use_cases.validation import validate_prompt
from app.domain.exceptions import (
    ExperimentNotFoundError,
    ExperimentRunningError,
    InvalidGenerationConfigError,
    PromptHashMismatchError,
)
from app.domain.experiments.experiment import (
    SWEEP_FILLER,
    SWEEP_FILLER_VERSION,
    Experiment,
    ExperimentKind,
    prompt_identity,
    validate_experiment_definition,
)
from app.domain.inference.generation import GenerationConfig

SWEEP_DEFAULT_MAX_NEW_TOKENS = 16


def verify_prompt(experiment: Experiment, prompt: str) -> None:
    """Raise ``PromptHashMismatchError`` unless ``prompt`` is exactly the defined prompt."""
    sha, _ = prompt_identity(prompt)
    if sha != experiment.prompt_sha256:
        raise PromptHashMismatchError("prompt does not match the experiment")


class ExperimentCatalog:
    def __init__(
        self,
        experiments: ExperimentRepository,
        benchmarks: BenchmarkRepository,
        runs_active: Callable[[str], bool],  # container: lambda id: experiment_runs.is_active(id)
        limits: InputLimits,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self._experiments = experiments
        self._benchmarks = benchmarks
        self._runs_active = runs_active
        self._limits = limits
        self._clock = clock
        self._id_factory = id_factory

    def create(
        self,
        name: str,
        question: str,
        kind: ExperimentKind,
        warmup_runs: int,
        measured_runs: int,
        config: GenerationConfig | None,
        prompt: str | None,
        sweep_targets: Sequence[int] | None,
    ) -> Experiment:
        if config is None:
            max_new = SWEEP_DEFAULT_MAX_NEW_TOKENS if kind == "context_sweep" else 64
            config = GenerationConfig(max_new_tokens=max_new)
        if config.max_new_tokens > self._limits.max_new_tokens:
            raise InvalidGenerationConfigError(
                f"max_new_tokens exceeds limit of {self._limits.max_new_tokens}"
            )
        targets = validate_experiment_definition(
            name, question, kind, warmup_runs, measured_runs, config, prompt is not None,
            sweep_targets,
        )  # fmt: skip
        sha: str | None = None
        chars: int | None = None
        if prompt is not None:
            validate_prompt(prompt, self._limits)
            sha, chars = prompt_identity(prompt)
        experiment = Experiment(
            experiment_id=self._id_factory(),
            name=name,
            question=question,
            kind=kind,
            created_at=self._clock(),
            warmup_runs=warmup_runs,
            measured_runs=measured_runs,
            config=config.as_dict(),
            prompt_sha256=sha,
            prompt_chars=chars,
            sweep_targets=targets,
            sweep_filler=SWEEP_FILLER if targets else None,
            sweep_filler_version=SWEEP_FILLER_VERSION if targets else None,
        )
        self._experiments.add(experiment)
        return experiment

    def get(self, experiment_id: str) -> Experiment:
        experiment = self._experiments.get(experiment_id)
        if experiment is None:
            raise ExperimentNotFoundError("experiment not found")
        return experiment

    def list(self, limit: int, offset: int) -> tuple[list[Experiment], int]:
        return self._experiments.list(limit, offset), self._experiments.count()

    def delete(self, experiment_id: str) -> None:
        self.get(experiment_id)
        if self._runs_active(experiment_id):
            raise ExperimentRunningError("experiment has an active run")
        self._benchmarks.delete_for_experiment(experiment_id)
        self._experiments.delete(experiment_id)
