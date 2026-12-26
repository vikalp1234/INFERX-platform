"""Thread-safe model lifecycle around ModelExecutionPort.

State changes are guarded by one lock. The port's slow ``load``/``unload`` run with the state
already set to LOADING/UNLOADING and the lock released, so other callers get a prompt
``ModelLoadingError`` instead of blocking.

With a timeout configured the port call runs in a daemon thread. A call that exceeds the timeout
cannot be killed: the state becomes ERROR and the abandoned thread, when it later returns, can
never change the state. A load that finishes late *successfully* is undone with ``unload`` (unless
a newer load attempt exists) so the process matches the ERROR state.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.domain.exceptions import (
    ModelBusyError,
    ModelLoadingError,
    ModelLoadTimeoutError,
    ModelNotLoadedError,
    ModelUnloadTimeoutError,
)
from app.domain.models.lifecycle import ModelLifecycle, ModelState
from app.domain.models.model_spec import ModelSpec

logger = logging.getLogger(__name__)


class _Call:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.error: BaseException | None = None
        self.finished = False
        self.abandoned = False


class ModelLifecycleService:
    def __init__(
        self,
        execution: ModelExecutionPort,
        spec: ModelSpec,
        load_timeout_s: float | None = None,
        unload_timeout_s: float | None = None,
        metrics: MetricsPort | None = None,
        precision: str = "checkpoint",
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._execution = execution
        self._spec = spec
        self._precision = precision
        self._load_timeout_s = load_timeout_s
        self._unload_timeout_s = unload_timeout_s
        self._attempt = 0
        self._lock = threading.Lock()
        self._lifecycle = ModelLifecycle()
        self._active = 0

    @property
    def state(self) -> ModelState:
        with self._lock:
            return self._lifecycle.state

    @property
    def active_inferences(self) -> int:
        with self._lock:
            return self._active

    def load(self) -> None:
        with self._lock:
            state = self._lifecycle.state
            if state is ModelState.READY:
                return
            if state is ModelState.BUSY:
                raise ModelBusyError("model is serving inference")
            if state in (ModelState.LOADING, ModelState.UNLOADING):
                raise ModelLoadingError("model is changing state")
            self._lifecycle.transition(ModelState.LOADING)
            self._attempt += 1
            attempt = self._attempt
        started = time.monotonic()
        try:
            in_time = self._run_bounded(
                lambda: self._execution.load(self._spec, self._precision),
                self._load_timeout_s,
                lambda: self._undo_stale_load(attempt),
            )
        except BaseException:
            with self._lock:
                self._lifecycle.transition(ModelState.ERROR)
            self._op_failed("load", "failed")
            raise
        if not in_time:
            with self._lock:
                self._lifecycle.transition(ModelState.ERROR)
            self._op_failed("load", "timeout")
            raise ModelLoadTimeoutError("model load timed out")
        self._metrics.observe("model_load_ms", (time.monotonic() - started) * 1000)
        with self._lock:
            self._lifecycle.transition(ModelState.READY)

    def unload(self) -> None:
        with self._lock:
            state = self._lifecycle.state
            if state is ModelState.UNLOADED:
                return
            if state is ModelState.BUSY:
                raise ModelBusyError("model is serving inference")
            if state in (ModelState.LOADING, ModelState.UNLOADING):
                raise ModelLoadingError("model is changing state")
            self._lifecycle.transition(ModelState.UNLOADING)
        started = time.monotonic()
        try:
            in_time = self._run_bounded(self._execution.unload, self._unload_timeout_s, None)
        except BaseException:
            with self._lock:
                self._lifecycle.transition(ModelState.UNLOADED)
            self._op_failed("unload", "failed")
            raise
        with self._lock:
            if in_time:
                self._lifecycle.transition(ModelState.UNLOADED)
            else:
                self._lifecycle.transition(ModelState.ERROR)
        if not in_time:
            self._op_failed("unload", "timeout")
            raise ModelUnloadTimeoutError("model unload timed out")
        self._metrics.observe("model_unload_ms", (time.monotonic() - started) * 1000)

    def _op_failed(self, op: str, outcome: str) -> None:
        self._metrics.increment("model_op_failures_total", {"op": op, "outcome": outcome})

    def _undo_stale_load(self, attempt: int) -> None:
        with self._lock:
            if self._attempt != attempt:
                return  # a newer load attempt owns the model now
        self._execution.unload()

    @staticmethod
    def _run_bounded(
        fn: Callable[[], None],
        timeout_s: float | None,
        on_late_success: Callable[[], None] | None,
    ) -> bool:
        """True if ``fn`` finished in time (its error is re-raised); False if it timed out."""
        if timeout_s is None:
            fn()
            return True
        call = _Call()

        def worker() -> None:
            error: BaseException | None = None
            try:
                fn()
            except BaseException as exc:
                error = exc
            with call.lock:
                call.error = error
                call.finished = True
                abandoned = call.abandoned
            call.done.set()
            if abandoned and error is None and on_late_success is not None:
                try:
                    on_late_success()
                except Exception as exc:  # best effort: the state is already ERROR
                    logger.warning(
                        "late_load_undo_failed", extra={"error_type": type(exc).__name__}
                    )

        threading.Thread(target=worker, name="inferx-lifecycle", daemon=True).start()
        if not call.done.wait(timeout_s):
            with call.lock:
                if not call.finished:
                    call.abandoned = True
                    return False
        if call.error is not None:
            raise call.error
        return True

    def ensure_available(self) -> None:
        """Raise unless the model can serve inference right now (READY or BUSY)."""
        with self._lock:
            self._check_available(self._lifecycle.state)

    @staticmethod
    def _check_available(state: ModelState) -> None:
        if state in (ModelState.UNLOADED, ModelState.ERROR):
            raise ModelNotLoadedError("model is not loaded")
        if state in (ModelState.LOADING, ModelState.UNLOADING):
            raise ModelLoadingError("model is changing state")

    @contextmanager
    def inference(self) -> Iterator[None]:
        with self._lock:
            state = self._lifecycle.state
            self._check_available(state)
            if state is ModelState.READY:
                self._lifecycle.transition(ModelState.BUSY)
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1
                if self._active == 0:
                    self._lifecycle.transition(ModelState.READY)
