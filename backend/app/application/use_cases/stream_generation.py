import logging
import threading
from collections.abc import Iterator
from contextlib import nullcontext

from app.application.dto.limits import InputLimits
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.request_context import current_request_id
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import RequestGate
from app.application.services.run_recorder import RunRecorder
from app.application.use_cases.validation import validate_prompt
from app.domain.exceptions import InvalidGenerationConfigError, ModelNotLoadedError
from app.domain.inference.generation import FinishReason, GenerationConfig
from app.domain.inference.streaming import StreamFinished, StreamItem

logger = logging.getLogger(__name__)


class StreamGeneration:
    def __init__(
        self,
        execution: ModelExecutionPort,
        limits: InputLimits,
        gate: RequestGate,
        lifecycle: ModelLifecycleService | None = None,
        recorder: RunRecorder | None = None,
        guard: CapabilityGuard | None = None,
    ) -> None:
        self._guard = guard
        self._execution = execution
        self._limits = limits
        self._gate = gate
        self._lifecycle = lifecycle
        self._recorder = recorder
        self._active_cancels: set[threading.Event] = set()
        self._active_lock = threading.Lock()

    def cancel_all(self) -> None:
        """Ask every active or queued stream to stop (used on shutdown)."""
        with self._active_lock:
            events = list(self._active_cancels)
        for event in events:
            event.set()

    def execute(
        self, prompt: str, config: GenerationConfig, cancel: threading.Event | None = None
    ) -> Iterator[StreamItem]:
        """Validate and pre-check eagerly (so callers can fail before streaming starts)."""
        if self._guard is not None:
            self._guard.require("streaming")
            self._guard.check_config(config)
        validate_prompt(prompt, self._limits)
        if config.max_new_tokens > self._limits.max_new_tokens:
            raise InvalidGenerationConfigError(
                f"max_new_tokens exceeds limit of {self._limits.max_new_tokens}"
            )
        if self._lifecycle is not None:
            self._lifecycle.ensure_available()
        elif not self._execution.is_loaded():
            raise ModelNotLoadedError("model is not loaded")
        self._gate.check_capacity()
        cancel = cancel if cancel is not None else threading.Event()
        return self._run(prompt, config, cancel, current_request_id())

    def _run(
        self,
        prompt: str,
        config: GenerationConfig,
        cancel: threading.Event,
        request_id: str,
    ) -> Iterator[StreamItem]:
        with self._active_lock:
            self._active_cancels.add(cancel)
        try:
            slot = self._gate.acquire(cancel)
        except BaseException:
            self._forget(cancel)
            raise
        try:
            busy = self._lifecycle.inference() if self._lifecycle else nullcontext()
            with busy:
                inner = None
                recorded = False
                try:
                    inner = self._execution.stream_generate(prompt, config, cancel)
                    for item in inner:
                        if isinstance(item, StreamFinished):
                            self._log_finished(item)
                            self._record_finished(request_id, config, item)
                            recorded = True
                        yield item
                except GeneratorExit:
                    if not recorded and self._recorder is not None:
                        self._recorder.record_cancelled("stream", request_id, config, None)
                    raise
                except Exception as exc:
                    logger.error("stream_failed", extra={"error_type": type(exc).__name__})
                    if not recorded and self._recorder is not None:
                        code = getattr(exc, "code", "internal_error")
                        self._recorder.record_failure("stream", request_id, config, code)
                    raise
                finally:
                    if inner is not None:
                        inner.close()
        finally:
            slot.release()
            self._forget(cancel)

    def _forget(self, cancel: threading.Event) -> None:
        with self._active_lock:
            self._active_cancels.discard(cancel)

    def _record_finished(
        self, request_id: str, config: GenerationConfig, item: StreamFinished
    ) -> None:
        if self._recorder is None:
            return
        if item.result.finish_reason is FinishReason.CANCELLED:
            self._recorder.record_cancelled("stream", request_id, config, item.result)
        else:
            self._recorder.record_success("stream", request_id, config, item.result)

    @staticmethod
    def _log_finished(item: StreamFinished) -> None:
        result = item.result
        extra: dict[str, object] = {
            "prompt_tokens": result.prompt_tokens,
            "output_tokens": result.output_tokens,
            "finish_reason": str(result.finish_reason) if result.finish_reason else None,
        }
        if result.timings is not None:
            extra.update(ttft_ms=result.timings.ttft_ms, total_ms=result.timings.total_ms)
        logger.info("stream_completed", extra=extra)
