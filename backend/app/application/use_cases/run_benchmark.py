"""Run a basic benchmark: warm-up + N measured generations, all raw observations kept.

Synchronous. One gate slot and the model's BUSY state are held for the whole run, so the
model cannot be unloaded mid-benchmark and a second benchmark queues or is rejected.
Prompt text is never stored. See ``LIMITATIONS`` for what this is not.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.dto.limits import InputLimits
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.use_cases.validation import validate_prompt
from app.domain.benchmarks.benchmark import (
    LIMITATIONS,
    BenchmarkObservation,
    BenchmarkRecord,
    validate_counts,
    validate_label,
)
from app.domain.exceptions import (
    InferenceFailedError,
    InvalidGenerationConfigError,
    ModelNotLoadedError,
)
from app.domain.inference.generation import GenerationConfig, GenerationResult
from app.domain.models.model_spec import ModelSpec

logger = logging.getLogger(__name__)


def _observation(index: int, result: GenerationResult) -> BenchmarkObservation:
    timings = result.timings
    if timings is None:
        raise InferenceFailedError("generation returned no timings")
    return BenchmarkObservation(
        index=index,
        output_tokens=result.output_tokens,
        ttft_ms=timings.ttft_ms,
        tpot_ms=timings.tpot_ms,
        decode_tps=timings.decode_tps,
        total_ms=timings.total_ms,
        token_offsets_ns=tuple(t - timings.request_start_ns for t in timings.token_timestamps_ns),
    )


class RunBenchmark:
    def __init__(
        self,
        execution: ModelExecutionPort,
        limits: InputLimits,
        gate: RequestGate,
        lifecycle: ModelLifecycleService,
        repository: BenchmarkRepository,
        probe: EnvironmentProbePort,
        spec: ModelSpec,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self._execution = execution
        self._limits = limits
        self._gate = gate
        self._lifecycle = lifecycle
        self._repository = repository
        self._probe = probe
        self._spec = spec
        self._clock = clock
        self._id_factory = id_factory

    def execute(
        self,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
    ) -> BenchmarkRecord:
        validate_prompt(prompt, self._limits)
        if config.max_new_tokens > self._limits.max_new_tokens:
            raise InvalidGenerationConfigError(
                f"max_new_tokens exceeds limit of {self._limits.max_new_tokens}"
            )
        validate_counts(warmup_runs, measured_runs)
        validate_label(label)
        with self._gate.acquire(), self._lifecycle.inference():
            prompt_tokens = self._execution.tokenize(prompt).count
            observations: list[BenchmarkObservation] = []
            error_code: str | None = None
            try:
                for _ in range(warmup_runs):
                    self._execution.generate(prompt, config)
                for index in range(measured_runs):
                    observations.append(
                        _observation(index, self._execution.generate(prompt, config))
                    )
            except ModelNotLoadedError:
                raise
            except Exception as exc:
                error_code = getattr(exc, "code", "internal_error")
                logger.error("benchmark_failed", extra={"error_type": type(exc).__name__})
            record = BenchmarkRecord(
                benchmark_id=self._id_factory(),
                created_at=self._clock(),
                label=label,
                status="failed" if error_code else "completed",
                error_code=error_code,
                model_id=self._spec.model_id,
                revision=self._spec.revision,
                prompt_tokens=prompt_tokens,
                config=config.as_dict(),
                warmup_runs=warmup_runs,
                measured_runs=measured_runs,
                observations=tuple(observations),
                environment=dict(self._probe.snapshot()),
                limitations=LIMITATIONS,
            )
        self._repository.add(record)
        return record
