"""Adds the loaded model's precision to an environment snapshot, so every record carries it."""

from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.ports.outbound.model_execution import ModelExecutionPort

NOT_LOADED = "not loaded"


class PrecisionAwareProbe:
    def __init__(self, inner: EnvironmentProbePort, execution: ModelExecutionPort) -> None:
        self._inner = inner
        self._execution = execution

    def snapshot(self) -> dict[str, str]:
        loaded = self._execution.loaded_precision()
        return {
            **self._inner.snapshot(),
            "precision": NOT_LOADED if loaded is None else loaded.requested,
            "resolved_dtype": NOT_LOADED if loaded is None else loaded.resolved,
        }
