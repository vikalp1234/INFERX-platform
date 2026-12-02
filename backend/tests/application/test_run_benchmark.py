import pytest

from app.application.dto.limits import InputLimits
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    InvalidBenchmarkConfigError,
    InvalidGenerationConfigError,
    InvalidPromptError,
    ModelNotLoadedError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.lifecycle import ModelState
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "SECRET-PROMPT-MARKER"


def make(execution=None, load=True, max_waiting=0):
    execution = execution or FakeModelExecution()
    lifecycle = ModelLifecycleService(execution, SPEC)
    if load:
        lifecycle.load()
    gate = RequestGate(GateConfig(1, max_waiting, 0.2))
    repo = InMemoryBenchmarkRepository()
    uc = RunBenchmark(
        execution,
        InputLimits(1000, 8),
        gate,
        lifecycle,
        repo,
        FakeEnvironmentProbe(),
        SPEC,
        id_factory=iter(f"id{i}" for i in range(100)).__next__,
    )
    return uc, execution, lifecycle, gate, repo


def run(uc, prompt="hello world", config=None, warmup=1, measured=3, label=None):
    return uc.execute(prompt, config or GenerationConfig(max_new_tokens=3), warmup, measured, label)


def test_runs_warmup_then_measured_and_discards_warmup():
    uc, ex, *_ = make()
    rec = run(uc, warmup=2, measured=3)
    assert ex.calls.count("generate") == 5
    assert len(rec.observations) == 3 and rec.warmup_runs == 2 and rec.measured_runs == 3
    assert rec.status == "completed" and rec.error_code is None
    assert [o.index for o in rec.observations] == [0, 1, 2]
    assert rec.prompt_tokens == 2 and rec.model_id == SPEC.model_id


def test_observations_carry_offsets_and_metrics():
    uc, *_ = make()
    o = run(uc).observations[0]
    assert o.token_offsets_ns == (1_000_000, 2_000_000, 3_000_000)
    assert o.ttft_ms == 1.0 and o.tpot_ms == 1.0 and o.output_tokens == 3
    assert o.total_ms == 4.0


def test_one_output_token_gives_null_tpot_and_tps():
    uc, *_ = make()
    o = run(uc, config=GenerationConfig(max_new_tokens=1)).observations[0]
    assert o.ttft_ms is not None and o.tpot_ms is None and o.decode_tps is None


def test_record_has_no_prompt_text_and_is_persisted():
    uc, _, _, _, repo = make()
    rec = run(uc, prompt=MARKER)
    assert MARKER not in repr(rec)
    assert repo.get(rec.benchmark_id) == rec
    assert rec.environment["python"] and rec.limitations


@pytest.mark.parametrize(
    "kwargs,error",
    [
        ({"warmup": -1}, InvalidBenchmarkConfigError),
        ({"measured": 0}, InvalidBenchmarkConfigError),
        ({"measured": 201}, InvalidBenchmarkConfigError),
        ({"label": "=x"}, InvalidBenchmarkConfigError),
        ({"prompt": "  "}, InvalidPromptError),
        ({"config": GenerationConfig(max_new_tokens=9)}, InvalidGenerationConfigError),
    ],
)
def test_limits_enforced_before_any_generation(kwargs, error):
    uc, ex, _, _, repo = make()
    with pytest.raises(error):
        run(uc, **kwargs)
    assert "generate" not in ex.calls and repo.count() == 0


def test_not_loaded_raises_and_persists_nothing():
    uc, _, _, gate, repo = make(load=False)
    with pytest.raises(ModelNotLoadedError):
        run(uc)
    assert repo.count() == 0 and gate.running == 0


def test_midrun_failure_persists_failed_record_with_partial_observations():
    uc, _, lifecycle, gate, repo = make(FakeModelExecution(fail_generate_after=3))
    rec = run(uc, warmup=1, measured=5)  # 1 warmup ok + 2 measured ok, then fails
    assert rec.status == "failed" and rec.error_code == "inference_failed"
    assert len(rec.observations) == 2 and rec.measured_runs == 5
    assert repo.get(rec.benchmark_id) == rec
    assert lifecycle.state is ModelState.READY and gate.running == 0


def test_holds_busy_state_for_whole_run_and_releases_after():
    seen = []

    class Spy(FakeModelExecution):
        def generate(self, prompt, config):
            seen.append(lifecycle.state)
            return super().generate(prompt, config)

    spy = Spy()
    uc, _, lifecycle, gate, _ = make(spy)
    run(uc, warmup=1, measured=2)
    assert seen == [ModelState.BUSY] * 3
    assert lifecycle.state is ModelState.READY and gate.running == 0


def test_unseeded_and_seeded_sampling_configs_accepted():
    uc, *_ = make()
    run(uc, config=GenerationConfig(max_new_tokens=2, temperature=0.8, seed=7), measured=1)
    run(uc, config=GenerationConfig(max_new_tokens=2, temperature=0.8), measured=1)


def test_cancel_before_start_stores_a_cancelled_record_and_releases_everything():
    import threading

    uc, ex, lifecycle, gate, repo = make()
    cancel = threading.Event()
    cancel.set()
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 1, 3, None, cancel)
    assert rec.status == "cancelled" and rec.error_code is None
    assert rec.observations == ()
    assert ex.calls.count("generate") == 0
    assert repo.get(rec.benchmark_id) is not None
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_cancel_from_progress_keeps_partial_observations_and_summaries():
    import threading

    uc, ex, lifecycle, gate, repo = make()
    cancel = threading.Event()

    def on_progress(done, total):
        if done == 2:
            cancel.set()

    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 1, 5, None, cancel, on_progress)
    assert rec.status == "cancelled"
    assert len(rec.observations) == 2
    assert rec.summaries["total_ms"].n == 2
    assert ex.calls.count("generate") == 3  # 1 warm-up + 2 measured, nothing after the cancel
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_progress_is_reported_after_each_measured_run():
    uc, *_ = make()
    seen = []
    uc.execute(
        "hello",
        GenerationConfig(max_new_tokens=3),
        1,
        3,
        None,
        None,
        lambda d, t: seen.append((d, t)),
    )
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_validate_runs_the_preflight_checks_without_touching_the_model():
    uc, ex, *_ = make()
    with pytest.raises(InvalidBenchmarkConfigError):
        uc.validate("hello", GenerationConfig(max_new_tokens=3), 1, 201, None)
    with pytest.raises(InvalidBenchmarkConfigError):
        uc.validate("hello", GenerationConfig(max_new_tokens=3), 1, 3, "=bad")
    assert "generate" not in ex.calls and "tokenize" not in ex.calls


def test_new_runs_record_protocol_hash_and_limitations_without_prompt_text():
    import hashlib

    from app.domain.benchmarks.benchmark import PROTOCOL_LIMITATIONS

    uc, *_ = make()
    prompt = f"{MARKER} hello"
    rec = uc.execute(prompt, GenerationConfig(max_new_tokens=3), 1, 3, None)
    assert rec.protocol_version == "inferx-bench-1"
    assert rec.prompt_sha256 == hashlib.sha256(prompt.encode()).hexdigest()
    assert rec.prompt_chars == len(prompt)
    assert rec.limitations == PROTOCOL_LIMITATIONS
    assert MARKER not in repr(rec)


def test_a_200_run_benchmark_completes_and_201_is_rejected_before_the_model_is_touched():
    uc, ex, *_ = make()
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 0, 200, None)
    assert rec.status == "completed" and len(rec.observations) == 200
    ex.calls.clear()
    with pytest.raises(InvalidBenchmarkConfigError, match="1..200"):
        uc.execute("hello", GenerationConfig(max_new_tokens=3), 0, 201, None)
    assert "generate" not in ex.calls
