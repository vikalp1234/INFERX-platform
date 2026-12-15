import pytest

from app.application.dto.limits import InputLimits
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.estimate_kv_cache import EstimateKvCache
from app.application.use_cases.generate_text import GenerateText
from app.application.use_cases.stream_generation import StreamGeneration
from app.domain.exceptions import OverloadedError, UnsupportedCapabilityError
from app.domain.inference.capabilities import EngineCapabilities
from app.domain.inference.generation import GenerationConfig
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.reduced_model_execution import ReducedModelExecution

LIMITS = InputLimits(max_prompt_chars=100, max_new_tokens=8)


class Flagged(FakeModelExecution):
    def __init__(self, **flags: bool) -> None:
        super().__init__()
        self._flags = flags

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(engine="flagged", engine_version="0", **self._flags)


def loaded(execution: FakeModelExecution) -> FakeModelExecution:
    from tests.contract.model_execution_contract import VALID_SPEC

    execution.load(VALID_SPEC)
    return execution


def busy_gate() -> RequestGate:
    gate = RequestGate(GateConfig(1, 0, 0.1))
    gate.acquire()  # never released: any later acquire would raise OverloadedError
    return gate


def test_generate_with_unsupported_top_k_raises_before_the_gate():
    fake = loaded(ReducedModelExecution())
    uc = GenerateText(fake, LIMITS, busy_gate(), guard=CapabilityGuard(fake))
    with pytest.raises(UnsupportedCapabilityError) as info:
        uc.execute("hello", GenerationConfig(temperature=0.5, top_k=5))
    assert info.value.names == ("top_k",)
    assert "generate" not in fake.calls


def test_generate_gate_is_still_reached_for_a_supported_request():
    fake = loaded(ReducedModelExecution())
    uc = GenerateText(fake, LIMITS, busy_gate(), guard=CapabilityGuard(fake))
    with pytest.raises(OverloadedError):
        uc.execute("hello", GenerationConfig(max_new_tokens=3, temperature=0.5, top_p=0.9))


def test_seed_zero_is_rejected_and_penalty_one_is_accepted():
    fake = loaded(ReducedModelExecution())
    uc = GenerateText(fake, LIMITS, guard=CapabilityGuard(fake))
    with pytest.raises(UnsupportedCapabilityError):
        uc.execute("hello", GenerationConfig(temperature=0.5, seed=0))
    assert (
        uc.execute(
            "hello", GenerationConfig(max_new_tokens=3, repetition_penalty=1.0)
        ).output_tokens
        >= 1
    )


def test_stream_requires_streaming_and_checks_config_before_the_gate():
    fake = loaded(Flagged(token_timings=True))
    uc = StreamGeneration(fake, LIMITS, busy_gate(), guard=CapabilityGuard(fake))
    with pytest.raises(UnsupportedCapabilityError) as info:
        uc.execute("hello", GenerationConfig())
    assert info.value.names == ("streaming",)
    fake2 = loaded(ReducedModelExecution())
    uc2 = StreamGeneration(fake2, LIMITS, busy_gate(), guard=CapabilityGuard(fake2))
    with pytest.raises(UnsupportedCapabilityError) as info2:
        uc2.execute("hello", GenerationConfig(temperature=0.5, seed=1))
    assert info2.value.names == ("seed",)


def test_kv_estimate_requires_the_capability():
    fake = loaded(Flagged())
    with pytest.raises(UnsupportedCapabilityError) as info:
        EstimateKvCache(fake, guard=CapabilityGuard(fake)).execute(tokens=10)
    assert info.value.names == ("kv_cache_estimate",)
