import threading
import time
from collections.abc import Iterator

from app.domain.exceptions import InferenceFailedError, ModelLoadError, ModelNotLoadedError
from app.domain.inference.capabilities import EngineCapabilities
from app.domain.inference.generation import (
    FinishReason,
    GenerationConfig,
    GenerationResult,
    TokenizationResult,
)
from app.domain.inference.kv_cache import ModelArchitecture
from app.domain.inference.precision import LoadedPrecision
from app.domain.inference.streaming import StreamFinished, StreamItem, TokenDelta
from app.domain.inference.timings import GenerationTimings
from app.domain.models.model_spec import ModelSpec

MISSING_MODEL_ID = "invalid/does-not-exist"


class FakeModelExecution:
    """In-memory ModelExecutionPort for tests. Whitespace tokenizer.

    Timings come from a synthetic clock (``tick_ns`` per step) and are test fixtures,
    not measurements.
    """

    ARCHITECTURE = ModelArchitecture(num_layers=2, num_kv_heads=2, head_dim=4, dtype_bytes=2)

    def __init__(
        self,
        fail_load: bool = False,
        fail_generate: bool = False,
        tick_ns: int = 1_000_000,
        delay_s: float = 0.0,
        fail_after: int | None = None,
        n_pieces: int = 3,
        load_gate: threading.Event | None = None,
        fail_generate_after: int | None = None,
        generate_delay_s: float = 0.0,
        unload_gate: threading.Event | None = None,
        checkpoint_dtype: str = "bfloat16",
        diverge_after: int | None = None,
        unsupported_precisions: tuple[str, ...] = (),
    ) -> None:
        self.diverge_after = diverge_after  # generate() ids differ after this many calls
        self.checkpoint_dtype = checkpoint_dtype  # what ``checkpoint`` resolves to
        self.unsupported_precisions = unsupported_precisions  # load() refuses these
        self.precision_loaded: LoadedPrecision | None = None
        self.unload_gate = unload_gate  # when set, unload() blocks until the event is set
        self.generate_delay_s = generate_delay_s  # sleep inside generate() (tests only)
        self.fail_generate_after = fail_generate_after  # generate() raises after this many ok calls
        self.generate_ok = 0
        self.load_gate = load_gate  # when set, load() blocks until the event is set
        self.load_entered = threading.Event()
        self.n_pieces = n_pieces  # how many tokens a full generation produces
        self.delay_s = delay_s  # sleep before each streamed delta
        self.fail_after = fail_after  # raise after this many streamed deltas
        self.cancel_observed = False
        self.deltas_sent = 0
        self.streams_closed = 0
        self.tick_ns = tick_ns
        self.configs: list[GenerationConfig] = []
        self.fail_load = fail_load
        self.fail_generate = fail_generate
        self.calls: list[str] = []
        self._loaded = False

    def load(self, spec: ModelSpec, precision: str = "checkpoint") -> None:
        self.calls.append("load")
        self.load_entered.set()
        if self.load_gate is not None:
            self.load_gate.wait(5)
        if self.fail_load or spec.model_id == MISSING_MODEL_ID:
            self._loaded = False
            raise ModelLoadError("model could not be loaded")
        if precision in self.unsupported_precisions:
            self._loaded = False
            self.precision_loaded = None
            raise ModelLoadError(f"precision {precision} is not supported")
        resolved = self.checkpoint_dtype if precision == "checkpoint" else precision
        self.precision_loaded = LoadedPrecision(precision, resolved)
        self._loaded = True

    def loaded_precision(self) -> LoadedPrecision | None:
        return self.precision_loaded if self._loaded else None

    def unload(self) -> None:
        self.calls.append("unload")
        if self.unload_gate is not None:
            self.unload_gate.wait(5)
        self._loaded = False

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine="fake",
            engine_version="0",
            streaming=True,
            cancellation=True,
            seed=True,
            top_k=True,
            top_p=True,
            repetition_penalty=True,
            token_timings=True,
            kv_cache_estimate=True,
            precisions=("checkpoint", "float32", "bfloat16", "float16", "int8_dynamic"),
        )

    def is_loaded(self) -> bool:
        return self._loaded

    def tokenize(self, text: str) -> TokenizationResult:
        self.calls.append("tokenize")
        if not self._loaded:
            raise ModelNotLoadedError("model is not loaded")
        words = tuple(text.split()) or ("",)
        return TokenizationResult(tuple(range(len(words))), words)

    def _pieces(self, config: GenerationConfig) -> list[str]:
        base = ["fake", " output", " text"] + [f" w{i}" for i in range(3, self.n_pieces)]
        pieces = base[: min(self.n_pieces, config.max_new_tokens)]
        if not config.is_greedy and config.seed is not None:
            pieces[0] = f"fake{config.seed % 1000}"
        return pieces

    def _finish_reason(self, config: GenerationConfig, n: int) -> FinishReason:
        return FinishReason.LENGTH if n == config.max_new_tokens else FinishReason.STOP

    def _result(self, prompt: str, config: GenerationConfig, pieces: list[str], reason):
        n = len(pieces)
        stamps = tuple((i + 1) * self.tick_ns for i in range(n))
        return GenerationResult(
            text="".join(pieces),
            prompt_tokens=self.tokenize(prompt).count,
            output_tokens=n,
            timings=GenerationTimings(0, stamps, (n + 1) * self.tick_ns),
            finish_reason=reason,
            token_ids=self._ids(n),
        )

    def _ids(self, n: int) -> tuple[int, ...]:
        shift = (
            100 if self.diverge_after is not None and self.generate_ok > self.diverge_after else 0
        )
        return tuple(i + shift for i in range(n))

    def generate(self, prompt: str, config: GenerationConfig) -> GenerationResult:
        self.calls.append("generate")
        if self.generate_delay_s:
            time.sleep(self.generate_delay_s)
        if not self._loaded:
            raise ModelNotLoadedError("model is not loaded")
        if self.fail_generate or (
            self.fail_generate_after is not None and self.generate_ok >= self.fail_generate_after
        ):
            raise InferenceFailedError("generation failed")
        self.generate_ok += 1
        self.configs.append(config)
        pieces = self._pieces(config)
        return self._result(prompt, config, pieces, self._finish_reason(config, len(pieces)))

    def stream_generate(
        self, prompt: str, config: GenerationConfig, cancel: threading.Event | None = None
    ) -> Iterator[StreamItem]:
        self.calls.append("stream_generate")
        if not self._loaded:
            raise ModelNotLoadedError("model is not loaded")
        self.configs.append(config)
        sent: list[str] = []
        try:
            for index, piece in enumerate(self._pieces(config)):
                if cancel is not None and cancel.is_set():
                    self.cancel_observed = True
                    yield StreamFinished(self._result(prompt, config, sent, FinishReason.CANCELLED))
                    return
                if self.delay_s:
                    time.sleep(self.delay_s)
                if self.fail_after is not None and index >= self.fail_after:
                    raise InferenceFailedError("generation failed")
                sent.append(piece)
                self.deltas_sent += 1
                yield TokenDelta(index, piece)
            reason = self._finish_reason(config, len(sent))
            if cancel is not None and cancel.is_set():
                self.cancel_observed = True
                reason = FinishReason.CANCELLED
            yield StreamFinished(self._result(prompt, config, sent, reason))
        finally:
            self.streams_closed += 1

    def architecture(self) -> ModelArchitecture:
        self.calls.append("architecture")
        if not self._loaded:
            raise ModelNotLoadedError("model is not loaded")
        return self.ARCHITECTURE
