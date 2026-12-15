from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.services.capability_guard import CapabilityGuard
from app.domain.inference.kv_cache import KvCacheEstimate, estimate_kv_cache


class EstimateKvCache:
    """Derive KV-cache size for ``tokens`` from the loaded model's architecture."""

    def __init__(self, execution: ModelExecutionPort, guard: CapabilityGuard | None = None) -> None:
        self._execution = execution
        self._guard = guard

    def execute(self, tokens: int) -> KvCacheEstimate:
        if self._guard is not None:
            self._guard.require("kv_cache_estimate")
        return estimate_kv_cache(self._execution.architecture(), tokens)
