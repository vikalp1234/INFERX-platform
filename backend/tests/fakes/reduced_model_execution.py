from app.domain.inference.capabilities import EngineCapabilities
from tests.fakes.fake_model_execution import FakeModelExecution


class ReducedModelExecution(FakeModelExecution):
    """A fake engine that declares fewer capabilities (test double, not a real engine).

    It stands in for an engine without seeding, top-k, repetition penalty or cancellation, so
    tests can prove those requests fail safely. It overrides only the declaration.
    """

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine="reduced",
            engine_version="0",
            streaming=True,
            top_p=True,
            token_timings=True,
            kv_cache_estimate=True,
        )
