from dataclasses import dataclass

from app.domain.inference.generation import GenerationConfig

CAPABILITY_NAMES: tuple[str, ...] = (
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
)


@dataclass(frozen=True)
class EngineCapabilities:
    """What an inference engine genuinely supports. Never emulated, never assumed.

    ``temperature``, ``max_new_tokens`` and greedy decoding are baseline for every engine and
    are not listed. A sampling control counts as *used* when it differs from its default
    (``seed=0`` is used; ``repetition_penalty=1.0`` is not).
    """

    engine: str
    engine_version: str
    streaming: bool = False
    cancellation: bool = False
    seed: bool = False
    top_k: bool = False
    top_p: bool = False
    repetition_penalty: bool = False
    token_timings: bool = False
    kv_cache_estimate: bool = False
    batching: bool = False
    quantization: bool = False
    precisions: tuple[str, ...] = ()  # load precisions the engine really supports

    def flags(self) -> dict[str, bool]:
        return {name: getattr(self, name) for name in CAPABILITY_NAMES}

    def unsupported(self, config: GenerationConfig) -> tuple[str, ...]:
        used = (
            ("top_k", config.top_k is not None),
            ("top_p", config.top_p is not None),
            ("repetition_penalty", config.repetition_penalty != 1.0),
            ("seed", config.seed is not None),
        )
        return tuple(name for name, is_used in used if is_used and not getattr(self, name))
