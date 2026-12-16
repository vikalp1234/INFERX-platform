"""Run an evaluation: every dataset item once, sequentially, scored in memory.

One gate slot and the model's BUSY state are held for the whole run, exactly as for a
benchmark. Dataset text, references and generated text exist only in local variables while an
item runs; the stored record holds scores, counts, timings, failure codes and the SHA-256 of
each output. See docs/evaluation-protocol.md.
"""

import hashlib
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.dto.limits import InputLimits
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.evaluation_repository import EvaluationRepository
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.metric_labels import record_inference, safe_error_code
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.use_cases.validation import validate_prompt
from app.domain.benchmarks.benchmark import validate_label
from app.domain.evaluation.dataset import Dataset
from app.domain.evaluation.evaluators import Evaluator, get_evaluator
from app.domain.evaluation.record import (
    PROTOCOL_LIMITATIONS,
    PROTOCOL_VERSION,
    EvaluationRecord,
    EvaluationStatus,
    ItemResult,
)
from app.domain.exceptions import (
    InferenceFailedError,
    InvalidGenerationConfigError,
    ModelNotLoadedError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec

logger = logging.getLogger(__name__)


class RunEvaluation:
    def __init__(
        self,
        execution: ModelExecutionPort,
        limits: InputLimits,
        gate: RequestGate,
        lifecycle: ModelLifecycleService,
        repository: EvaluationRepository,
        probe: EnvironmentProbePort,
        spec: ModelSpec,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
        guard: CapabilityGuard | None = None,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._execution = execution
        self._limits = limits
        self._gate = gate
        self._lifecycle = lifecycle
        self._repository = repository
        self._probe = probe
        self._spec = spec
        self._clock = clock
        self._id_factory = id_factory
        self._guard = guard

    def validate(
        self, dataset: Dataset, evaluator_name: str, config: GenerationConfig, label: str | None
    ) -> Evaluator:
        """Pre-flight checks only; never touches the model. Every item is checked up front."""
        if self._guard is not None:
            self._guard.require("token_timings")
            self._guard.check_config(config)
        evaluator = get_evaluator(evaluator_name)
        if config.max_new_tokens > self._limits.max_new_tokens:
            raise InvalidGenerationConfigError(
                f"max_new_tokens exceeds limit of {self._limits.max_new_tokens}"
            )
        validate_label(label)
        for item in dataset.items:
            validate_prompt(item.prompt, self._limits)
        return evaluator

    def _score_item(
        self,
        index: int,
        prompt: str,
        reference: str,
        evaluator: Evaluator,
        config: GenerationConfig,
    ) -> ItemResult:
        try:
            result = self._execution.generate(prompt, config)
            timings = result.timings
            if timings is None:
                raise InferenceFailedError("generation returned no timings")
            record_inference(
                self._metrics,
                "evaluation_item",
                "completed",
                None,
                timings.ttft_ms,
                timings.total_ms,
                result.output_tokens,
            )
            return ItemResult(
                index=index,
                status="scored",
                score=evaluator.score(result.text, reference),
                failure_code=None,
                prompt_tokens=result.prompt_tokens,
                output_tokens=result.output_tokens,
                ttft_ms=timings.ttft_ms,
                total_ms=timings.total_ms,
                output_sha256=hashlib.sha256(result.text.encode()).hexdigest(),
            )
        except ModelNotLoadedError:
            raise
        except Exception as exc:
            logger.error("evaluation_item_failed", extra={"error_type": type(exc).__name__})
            # Only INFERX's own string codes are recorded; a foreign exception's `code` may be
            # an int (urllib's HTTPError) or arbitrary text.
            code = safe_error_code(getattr(exc, "code", None))
            record_inference(self._metrics, "evaluation_item", "failed", code)
            return ItemResult(index, "failed", None, code, None, None, None, None, None)

    def execute(
        self,
        dataset: Dataset,
        evaluator_name: str,
        config: GenerationConfig,
        label: str | None,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> EvaluationRecord:
        """Run the evaluation. A set ``cancel`` event stops it before the next item and stores
        the partial record as ``cancelled``."""
        evaluator = self.validate(dataset, evaluator_name, config, label)
        total = len(dataset.items)
        results: list[ItemResult] = []
        status: EvaluationStatus = "completed"
        with self._gate.acquire(cancel), self._lifecycle.inference():
            for index, item in enumerate(dataset.items):
                if cancel is not None and cancel.is_set():
                    status = "cancelled"
                    break
                results.append(
                    self._score_item(index, item.prompt, item.reference, evaluator, config)
                )
                if on_progress is not None:
                    on_progress(index + 1, total)
            record = EvaluationRecord(
                evaluation_id=self._id_factory(),
                created_at=self._clock(),
                label=label,
                status=status,
                error_code=None,
                model_id=self._spec.model_id,
                revision=self._spec.revision,
                evaluator_name=evaluator.name,
                evaluator_version=evaluator.version,
                dataset=dataset.provenance,
                config=config.as_dict(),
                items=tuple(results),
                environment=dict(self._probe.snapshot()),
                limitations=PROTOCOL_LIMITATIONS,
                protocol_version=PROTOCOL_VERSION,
            )
        self._repository.add(record)
        return record
