"""Build and store InferenceRunRecords. Never stores text; never raises into inference."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.ports.outbound.run_repository import RunRepository
from app.application.services.metric_labels import record_inference
from app.domain.inference.generation import GenerationConfig, GenerationResult
from app.domain.inference.run_record import InferenceRunRecord
from app.domain.models.model_spec import ModelSpec

logger = logging.getLogger(__name__)

Kind = Literal["generate", "stream"]
Status = Literal["completed", "failed", "cancelled"]


class RunRecorder:
    def __init__(
        self,
        repository: RunRepository,
        probe: EnvironmentProbePort,
        spec: ModelSpec,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        metrics: MetricsPort | None = None,
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._repository = repository
        self._probe = probe
        self._spec = spec
        self._clock = clock
        self._environment: dict[str, str] | None = None

    def record_success(
        self, kind: Kind, request_id: str, config: GenerationConfig, result: GenerationResult
    ) -> None:
        self._store(kind, request_id, config, "completed", result, None)

    def record_failure(
        self, kind: Kind, request_id: str, config: GenerationConfig, error_code: str
    ) -> None:
        self._store(kind, request_id, config, "failed", None, error_code)

    def record_cancelled(
        self,
        kind: Kind,
        request_id: str,
        config: GenerationConfig,
        result: GenerationResult | None,
    ) -> None:
        self._store(kind, request_id, config, "cancelled", result, None)

    def _store(
        self,
        kind: Kind,
        request_id: str,
        config: GenerationConfig,
        status: Status,
        result: GenerationResult | None,
        error_code: str | None,
    ) -> None:
        timings = result.timings if result is not None else None
        record_inference(
            self._metrics,
            kind,
            status,
            error_code,
            timings.ttft_ms if timings else None,
            timings.total_ms if timings else None,
            result.output_tokens if result else None,
        )
        try:
            self._repository.add(self._build(kind, request_id, config, status, result, error_code))
        except Exception as exc:
            logger.error("persist_failed", extra={"error_type": type(exc).__name__})

    def _build(
        self,
        kind: Kind,
        request_id: str,
        config: GenerationConfig,
        status: Status,
        result: GenerationResult | None,
        error_code: str | None,
    ) -> InferenceRunRecord:
        environment = self._environment
        if environment is None:
            environment = dict(self._probe.snapshot())
            # Read while the model was being unloaded: true of nothing, so never remembered.
            if environment.get("precision") != "not loaded":
                self._environment = environment
        timings = result.timings if result is not None else None
        offsets: tuple[int, ...] = ()
        if timings is not None:
            offsets = tuple(t - timings.request_start_ns for t in timings.token_timestamps_ns)
        return InferenceRunRecord(
            request_id=request_id,
            created_at=self._clock(),
            kind=kind,
            model_id=self._spec.model_id,
            revision=self._spec.revision,
            status=status,
            finish_reason=str(result.finish_reason) if result and result.finish_reason else None,
            error_code=error_code,
            prompt_tokens=result.prompt_tokens if result else None,
            output_tokens=result.output_tokens if result else None,
            config=config.as_dict(),
            token_offsets_ns=offsets,
            ttft_ms=timings.ttft_ms if timings else None,
            tpot_ms=timings.tpot_ms if timings else None,
            decode_tps=timings.decode_tps if timings else None,
            total_ms=timings.total_ms if timings else None,
            environment=environment,
        )
