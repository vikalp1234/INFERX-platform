"""Thread-safe model lifecycle around ModelExecutionPort.

State changes are guarded by one lock. The port's slow ``load``/``unload`` run with the state
already set to LOADING/UNLOADING and the lock released, so other callers get a prompt
``ModelLoadingError`` instead of blocking. Load/unload timeouts are deferred to v1.1.x.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.domain.exceptions import (
    ModelBusyError,
    ModelLoadingError,
    ModelNotLoadedError,
)
from app.domain.models.lifecycle import ModelLifecycle, ModelState
from app.domain.models.model_spec import ModelSpec


class ModelLifecycleService:
    def __init__(self, execution: ModelExecutionPort, spec: ModelSpec) -> None:
        self._execution = execution
        self._spec = spec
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
        try:
            self._execution.load(self._spec)
        except BaseException:
            with self._lock:
                self._lifecycle.transition(ModelState.ERROR)
            raise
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
        try:
            self._execution.unload()
        finally:
            with self._lock:
                self._lifecycle.transition(ModelState.UNLOADED)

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
