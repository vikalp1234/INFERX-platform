from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.domain.exceptions import UnsupportedCapabilityError
from app.domain.inference.capabilities import CAPABILITY_NAMES
from app.domain.inference.generation import GenerationConfig


class CapabilityGuard:
    """Rejects, before any work starts, what the configured engine does not support."""

    def __init__(self, execution: ModelExecutionPort) -> None:
        self._execution = execution

    def check_config(self, config: GenerationConfig) -> None:
        names = self._execution.capabilities().unsupported(config)
        if names:
            raise UnsupportedCapabilityError(names)

    def require(self, *names: str) -> None:
        unknown = [n for n in names if n not in CAPABILITY_NAMES]
        if unknown:
            raise ValueError(f"unknown capability: {', '.join(unknown)}")
        flags = self._execution.capabilities().flags()
        missing = tuple(n for n in names if not flags[n])
        if missing:
            raise UnsupportedCapabilityError(missing)
