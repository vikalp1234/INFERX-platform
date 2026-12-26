"""Run a basic benchmark: warm-up + N measured generations, all raw observations kept.

Synchronous. One gate slot and the model's BUSY state are held for the whole run, so the
model cannot be unloaded mid-benchmark and a second benchmark queues or is rejected.
Prompt text is never stored (only its SHA-256 and length). See ``PROTOCOL_LIMITATIONS`` and
docs/benchmark-protocol.md for what this is not.
"""

import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.experiment_tag import ExperimentTag
from app.application.dto.limits import InputLimits
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort, OutputCallback
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.request_context import request_id_var
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.metric_labels import record_inference
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.services.resource_sampler import ResourceSampler
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.application.use_cases.validation import validate_prompt
from app.domain.benchmarks.benchmark import BenchmarkRecord, validate_counts, validate_label
from app.domain.exceptions import InvalidGenerationConfigError
from app.domain.inference.generation import GenerationConfig
from app.domain.inference.precision import validate_precision
from app.domain.models.model_spec import ModelSpec

logger = logging.getLogger(__name__)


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
        measurer: BenchmarkWorkerPort | None = None,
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
        self._measurer: BenchmarkWorkerPort = measurer or MeasureBenchmark(
            execution, probe, spec, clock, id_factory, sampler
        )

    def _count(self, record: BenchmarkRecord) -> None:
        """Count the finished record's runs; the measurer may live in another process."""
        for obs in record.observations:
            record_inference(
                self._metrics,
                "benchmark_run",
                "completed",
                None,
                obs.ttft_ms,
                obs.total_ms,
                obs.output_tokens,
            )
        if record.status == "failed":
            record_inference(self._metrics, "benchmark_run", "failed", record.error_code)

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

    @contextmanager
    def hold(self, cancel: threading.Event | None = None) -> Iterator[None]:
        """Keep the gate slot and the model busy across several ``execute(held=True)`` calls."""
        with self._gate.acquire(cancel), self._lifecycle.inference():
            yield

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
        on_attempt: Callable[[int], None] | None = None,
        precision: str | None = None,
        on_output: OutputCallback | None = None,
        held: bool = False,
    ) -> BenchmarkRecord:
        """Run the benchmark. A set ``cancel`` event stops it before the next generation and
        stores the partial record as ``cancelled``."""
        self.validate(prompt, config, warmup_runs, measured_runs, label)
        if precision is not None:
            validate_precision(precision)
        task = BenchmarkTask(
            prompt, config, warmup_runs, measured_runs, label, tag, request_id_var.get(),
            precision, on_output is not None,
        )  # fmt: skip
        with nullcontext() if held else self.hold(cancel):
            record = self._measurer.run(task, cancel, on_progress, on_attempt, on_output)
        self._count(record)
        self._repository.add(record)
        return record
