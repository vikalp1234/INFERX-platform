"""Run a basic benchmark: warm-up + N measured generations, all raw observations kept.

Synchronous. One gate slot and the model's BUSY state are held for the whole run, so the
model cannot be unloaded mid-benchmark and a second benchmark queues or is rejected.
Prompt text is never stored (only its SHA-256 and length). See ``PROTOCOL_LIMITATIONS`` and
docs/benchmark-protocol.md for what this is not.
"""

import hashlib
import logging
import threading
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime

from app.application.dto.experiment_tag import ExperimentTag
from app.application.dto.limits import InputLimits
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.metric_labels import record_inference
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.services.resource_sampler import ResourceSampler, SamplingWindow
from app.application.use_cases.validation import validate_prompt
from app.domain.benchmarks.benchmark import (
    PROTOCOL_LIMITATIONS,
    PROTOCOL_LIMITATIONS_SAMPLING_OFF,
    PROTOCOL_VERSION,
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
        sampler: ResourceSampler | None = None,
        guard: CapabilityGuard | None = None,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._guard = guard
        self._execution = execution
        self._limits = limits
        self._gate = gate
        self._lifecycle = lifecycle
        self._repository = repository
        self._probe = probe
        self._spec = spec
        self._clock = clock
        self._id_factory = id_factory
        self._sampler = sampler

    def _count_run(self, result: GenerationResult) -> None:
        t = result.timings
        record_inference(
            self._metrics,
            "benchmark_run",
            "completed",
            None,
            t.ttft_ms if t else None,
            t.total_ms if t else None,
            result.output_tokens,
        )

    def _sampling(self) -> AbstractContextManager[SamplingWindow | None]:
        return self._sampler.measure() if self._sampler is not None else nullcontext(None)

    def validate(
        self,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
    ) -> None:
        """Pre-flight checks only; never touches the model."""
        if self._guard is not None:
            self._guard.require("token_timings")
            self._guard.check_config(config)
        validate_prompt(prompt, self._limits)
        if config.max_new_tokens > self._limits.max_new_tokens:
            raise InvalidGenerationConfigError(
                f"max_new_tokens exceeds limit of {self._limits.max_new_tokens}"
            )
        validate_counts(warmup_runs, measured_runs)
        validate_label(label)

    def execute(
        self,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        tag: ExperimentTag | None = None,
    ) -> BenchmarkRecord:
        """Run the benchmark. A set ``cancel`` event stops it before the next generation and
        stores the partial record as ``cancelled``."""
        self.validate(prompt, config, warmup_runs, measured_runs, label)
        cancelled = False
        with self._gate.acquire(cancel), self._lifecycle.inference():
            prompt_tokens = self._execution.tokenize(prompt).count
            observations: list[BenchmarkObservation] = []
            window: SamplingWindow | None = None
            error_code: str | None = None
            try:
                for _ in range(warmup_runs):
                    if cancel is not None and cancel.is_set():
                        cancelled = True
                        break
                    self._execution.generate(prompt, config)
                if not cancelled:
                    # Resources are sampled over the measured runs only (not warm-ups).
                    with self._sampling() as window:
                        for index in range(measured_runs):
                            if cancel is not None and cancel.is_set():
                                cancelled = True
                                break
                            result = self._execution.generate(prompt, config)
                            observations.append(_observation(index, result))
                            self._count_run(result)
                            if on_progress is not None:
                                on_progress(index + 1, measured_runs)
            except ModelNotLoadedError:
                raise
            except Exception as exc:
                error_code = getattr(exc, "code", "internal_error")
                record_inference(self._metrics, "benchmark_run", "failed", error_code)
                logger.error("benchmark_failed", extra={"error_type": type(exc).__name__})
            sampling = self._sampler is not None and self._sampler.enabled
            record = BenchmarkRecord(
                benchmark_id=self._id_factory(),
                created_at=self._clock(),
                label=label,
                status="failed" if error_code else ("cancelled" if cancelled else "completed"),
                error_code=error_code,
                model_id=self._spec.model_id,
                revision=self._spec.revision,
                prompt_tokens=prompt_tokens,
                config=config.as_dict(),
                warmup_runs=warmup_runs,
                measured_runs=measured_runs,
                observations=tuple(observations),
                environment=dict(self._probe.snapshot()),
                limitations=PROTOCOL_LIMITATIONS if sampling else PROTOCOL_LIMITATIONS_SAMPLING_OFF,
                protocol_version=PROTOCOL_VERSION,
                prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                prompt_chars=len(prompt),
                resources=None if window is None else window.summary(),
                experiment_id=None if tag is None else tag.experiment_id,
                experiment_run_id=None if tag is None else tag.run_id,
                point_index=None if tag is None else tag.point_index,
                point_label=None if tag is None else tag.point_label,
                kv_cache_estimate_bytes=None if tag is None else tag.kv_cache_estimate_bytes,
            )
        self._repository.add(record)
        return record
