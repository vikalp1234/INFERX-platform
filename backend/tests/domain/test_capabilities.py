from app.domain.exceptions import UnsupportedCapabilityError
from app.domain.inference.capabilities import CAPABILITY_NAMES, EngineCapabilities
from app.domain.inference.generation import GenerationConfig


def caps(**flags: bool) -> EngineCapabilities:
    return EngineCapabilities(engine="x", engine_version="1", **flags)


def test_flags_lists_all_ten_in_order():
    assert list(caps().flags()) == [
        "streaming",
        "cancellation",
        "seed",
        "top_k",
        "top_p",
        "repetition_penalty",
        "token_timings",
        "kv_cache_estimate",
        "batching",
        "quantization",
    ]
    assert tuple(caps().flags()) == CAPABILITY_NAMES
    assert not any(caps().flags().values())


def test_default_config_uses_nothing():
    assert caps().unsupported(GenerationConfig()) == ()


def test_seed_zero_is_used():
    assert caps().unsupported(GenerationConfig(temperature=0.5, seed=0)) == ("seed",)


def test_top_k_one_is_used():
    assert caps().unsupported(GenerationConfig(temperature=0.5, top_k=1)) == ("top_k",)


def test_repetition_penalty_one_is_unused_and_other_values_are_used():
    assert caps().unsupported(GenerationConfig(repetition_penalty=1.0)) == ()
    assert caps().unsupported(GenerationConfig(repetition_penalty=1.1)) == ("repetition_penalty",)


def test_supported_controls_are_not_listed_and_order_is_fixed():
    cfg = GenerationConfig(temperature=0.5, top_k=5, top_p=0.9, repetition_penalty=1.2, seed=3)
    assert caps(top_k=True).unsupported(cfg) == ("top_p", "repetition_penalty", "seed")


def test_error_message_names_controls_and_carries_names():
    err = UnsupportedCapabilityError(("top_k", "seed"))
    assert str(err) == "this engine does not support: top_k, seed"
    assert err.names == ("top_k", "seed")
    assert err.code == "unsupported_capability"


def test_precisions_default_to_none_and_are_not_a_capability_flag():
    from app.domain.inference.capabilities import CAPABILITY_NAMES, EngineCapabilities

    caps = EngineCapabilities(engine="x", engine_version="1")
    assert caps.precisions == ()
    assert "precisions" not in CAPABILITY_NAMES and "precisions" not in caps.flags()
