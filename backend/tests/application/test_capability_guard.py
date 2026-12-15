import pytest

from app.application.services.capability_guard import CapabilityGuard
from app.domain.exceptions import UnsupportedCapabilityError
from app.domain.inference.capabilities import EngineCapabilities
from app.domain.inference.generation import GenerationConfig


class Stub:
    def __init__(self, **flags: bool) -> None:
        self._caps = EngineCapabilities(engine="stub", engine_version="0", **flags)

    def capabilities(self) -> EngineCapabilities:
        return self._caps


def test_check_config_raises_for_an_unsupported_control():
    guard = CapabilityGuard(Stub(top_p=True))
    with pytest.raises(UnsupportedCapabilityError) as info:
        guard.check_config(GenerationConfig(temperature=0.5, top_k=5, top_p=0.9))
    assert info.value.names == ("top_k",)


def test_check_config_passes_when_supported():
    CapabilityGuard(Stub(top_k=True)).check_config(GenerationConfig(temperature=0.5, top_k=5))


def test_require_passes_and_raises_naming_the_capability():
    CapabilityGuard(Stub(token_timings=True)).require("token_timings")
    with pytest.raises(UnsupportedCapabilityError) as info:
        CapabilityGuard(Stub()).require("token_timings", "streaming")
    assert info.value.names == ("token_timings", "streaming")


def test_require_unknown_name_is_a_programming_error():
    with pytest.raises(ValueError):
        CapabilityGuard(Stub()).require("nope")
