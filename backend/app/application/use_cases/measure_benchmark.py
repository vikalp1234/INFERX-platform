"""Measure one benchmark: warm-ups, then N measured generations, all raw observations kept.

This is the measuring half of the benchmark protocol (see ``RunBenchmark`` for admission and
persistence). It holds no gate, lifecycle or repository, so it can run in this process or in a
worker process. Prompt text is never stored (only its SHA-256 and length).
"""

import hashlib
import logging
import threading
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import OutputCallback
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.resource_sampler import ResourceSampler, SamplingWindow
from app.domain.benchmarks.benchmark import (
    PROTOCOL_LIMITATIONS,
    PROTOCOL_LIMITATIONS_SAMPLING_OFF,
    PROTOCOL_VERSION,
    BenchmarkObservation,
    BenchmarkRecord,
)
from app.domain.exceptions import (
    InferenceFailedError,
    InvalidBenchmarkConfigError,
    ModelNotLoadedError,
)
from app.domain.inference.generation import GenerationResult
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


class MeasureBenchmark:
    def __init__(
        self,
        execution: ModelExecutionPort,
        probe: EnvironmentProbePort,
        spec: ModelSpec,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
        sampler: ResourceSampler | None = None,
    ) -> None:
        self._execution = execution
        self._probe = probe
        self._spec = spec
        self._clock = clock
        self._id_factory = id_factory
        self._sampler = sampler

    def _require_precision(self, wanted: str | None) -> None:
        if wanted is None or wanted == "checkpoint":
            return
        loaded = self._execution.loaded_precision()
        if loaded is None or loaded.requested != wanted:
            raise InvalidBenchmarkConfigError("the engine is loaded in a different precision")

    def _sampling(self) -> AbstractContextManager[SamplingWindow | None]:
        return self._sampler.measure() if self._sampler is not None else nullcontext(None)

    def run(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_output: OutputCallback | None = None,
    ) -> BenchmarkRecord:
        prompt, config = task.prompt, task.config
        self._require_precision(task.precision)
        prompt_tokens = self._execution.tokenize(prompt).count
        observations: list[BenchmarkObservation] = []
        first_ids: tuple[int, ...] | None = None
        same_output = True
        window: SamplingWindow | None = None
        error_code: str | None = None
        cancelled = False
        try:
            for _ in range(task.warmup_runs):
                if cancel is not None and cancel.is_set():
                    cancelled = True
                    break
                self._execution.generate(prompt, config)
            if not cancelled:
                # Resources are sampled over the measured runs only (not warm-ups).
                with self._sampling() as window:
                    for index in range(task.measured_runs):
                        if cancel is not None and cancel.is_set():
                            cancelled = True
                            break
                        result = self._execution.generate(prompt, config)
                        observations.append(_observation(index, result))
                        if first_ids is None:
                            first_ids = result.token_ids
                        elif result.token_ids != first_ids:
                            same_output = False
                        if on_progress is not None:
                            on_progress(index + 1, task.measured_runs)
        except ModelNotLoadedError:
            raise
        except Exception as exc:
            error_code = getattr(exc, "code", "internal_error")
            logger.error("benchmark_failed", extra={"error_type": type(exc).__name__})
        if (
            task.capture_output
            and on_output is not None
            and first_ids is not None
            and not cancelled
            and error_code is None
        ):
            on_output(first_ids, same_output)
        sampling = self._sampler is not None and self._sampler.enabled
        tag = task.tag
        return BenchmarkRecord(
            benchmark_id=self._id_factory(),
            created_at=self._clock(),
            label=task.label,
            status="failed" if error_code else ("cancelled" if cancelled else "completed"),
            error_code=error_code,
            model_id=self._spec.model_id,
            revision=self._spec.revision,
            prompt_tokens=prompt_tokens,
            config=config.as_dict(),
            warmup_runs=task.warmup_runs,
            measured_runs=task.measured_runs,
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
