import threading

import pytest

from app.application.dto.limits import InputLimits
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.services.resource_sampler import SAMPLER_THREAD_NAME, ResourceSampler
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
from tests.fakes.fake_resource_probe import FakeResourceProbe
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "SECRET-PROMPT-MARKER"


def make(execution=None, load=True, max_waiting=0, sampler=None):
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
        sampler=sampler,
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

    uc, *_ = make(sampler=ResourceSampler(FakeResourceProbe(), interval_ms=5000))
    prompt = f"{MARKER} hello"
    rec = uc.execute(prompt, GenerationConfig(max_new_tokens=3), 1, 3, None)
    assert rec.protocol_version == "inferx-bench-2"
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


# --- resource sampling (inferx-bench-2) ---------------------------------------------------


class OrderedExecution(FakeModelExecution):
    """Appends "generate" to a shared event list so tests can see ordering against probe reads."""

    def __init__(self, events, **kwargs):
        super().__init__(**kwargs)
        self.events = events

    def generate(self, prompt, config):
        self.events.append("generate")
        return super().generate(prompt, config)


def sampler_threads():
    return [t for t in threading.enumerate() if t.name == SAMPLER_THREAD_NAME]


def test_sampling_window_covers_only_the_measured_runs():
    events: list[str] = []
    probe = FakeResourceProbe(events=events)
    uc, *_ = make(OrderedExecution(events), sampler=ResourceSampler(probe, interval_ms=5000))
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 2, 3, None)
    assert events == ["generate"] * 2 + ["read"] + ["generate"] * 3 + ["read"]
    assert rec.resources is not None and rec.resources.samples == 2
    assert rec.resources.interval_ms == 5000 and rec.resources.gpu == "not captured"
    assert sampler_threads() == []


def test_no_sampler_or_interval_zero_stores_no_resources_and_says_so():
    from app.domain.benchmarks.benchmark import (
        PROTOCOL_LIMITATIONS,
        PROTOCOL_LIMITATIONS_SAMPLING_OFF,
    )

    uc, *_ = make()
    rec = run(uc)
    assert rec.resources is None and rec.limitations == PROTOCOL_LIMITATIONS_SAMPLING_OFF
    probe = FakeResourceProbe()
    uc, *_ = make(sampler=ResourceSampler(probe, interval_ms=0))
    rec = run(uc)
    assert rec.resources is None and probe.calls == 0
    assert rec.limitations == PROTOCOL_LIMITATIONS_SAMPLING_OFF
    uc, *_ = make(sampler=ResourceSampler(FakeResourceProbe(), interval_ms=5000))
    assert run(uc).limitations == PROTOCOL_LIMITATIONS


def test_cancel_mid_run_keeps_the_partial_resource_summary_and_no_thread():
    probe = FakeResourceProbe()
    uc, *_ = make(sampler=ResourceSampler(probe, interval_ms=5000))
    cancel = threading.Event()

    def on_progress(done, total):
        if done == 2:
            cancel.set()

    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 1, 5, None, cancel, on_progress)
    assert rec.status == "cancelled" and len(rec.observations) == 2
    assert rec.resources is not None and rec.resources.samples == 2
    assert sampler_threads() == []


def test_cancel_during_warmup_never_opens_the_sampling_window():
    probe = FakeResourceProbe()
    uc, *_ = make(sampler=ResourceSampler(probe, interval_ms=5000))
    cancel = threading.Event()
    cancel.set()
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 1, 3, None, cancel)
    assert rec.status == "cancelled" and rec.resources is None and probe.calls == 0


def test_failed_generation_keeps_partial_resources_and_no_thread():
    probe = FakeResourceProbe()
    uc, *_ = make(
        FakeModelExecution(fail_generate_after=2),
        sampler=ResourceSampler(probe, interval_ms=5000),
    )
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 0, 5, None)
    assert rec.status == "failed" and len(rec.observations) == 2
    assert rec.resources is not None and rec.resources.samples == 2
    assert sampler_threads() == []


def test_a_probe_that_raises_does_not_change_the_benchmark():
    baseline, *_ = make()
    expected = run(baseline, measured=4)
    uc, *_ = make(sampler=ResourceSampler(FakeResourceProbe(raise_always=True), interval_ms=10))
    rec = run(uc, measured=4)
    assert rec.status == expected.status == "completed"
    assert rec.observations == expected.observations
    assert rec.resources is None
    uc, *_ = make(sampler=ResourceSampler(FakeResourceProbe(raise_at=2), interval_ms=5000))
    rec = run(uc, measured=4)
    assert rec.status == "completed" and len(rec.observations) == 4
    assert rec.resources is not None and rec.resources.error == "RuntimeError"
    assert "secret-probe-detail" not in repr(rec)
    assert sampler_threads() == []


def test_a_200_run_benchmark_with_sampling_leaves_no_sampler_thread():
    uc, *_ = make(sampler=ResourceSampler(FakeResourceProbe(), interval_ms=5))
    rec = uc.execute("hello", GenerationConfig(max_new_tokens=3), 0, 200, None)
    assert rec.status == "completed" and rec.resources is not None
    assert sampler_threads() == []


def test_experiment_tag_is_copied_onto_the_record():
    from app.application.dto.experiment_tag import ExperimentTag

    uc, _, _, _, repo = make()
    tag = ExperimentTag("e1", "r1", 2, "context=64 tokens", 4096)
    rec = uc.execute("hello world", GenerationConfig(max_new_tokens=3), 0, 1, None, tag=tag)
    assert (rec.experiment_id, rec.experiment_run_id, rec.point_index) == ("e1", "r1", 2)
    assert (rec.point_label, rec.kv_cache_estimate_bytes) == ("context=64 tokens", 4096)
    assert repo.get(rec.benchmark_id) == rec


def test_without_a_tag_the_experiment_fields_are_none():
    uc, *_ = make()
    rec = run(uc)
    assert (rec.experiment_id, rec.experiment_run_id, rec.point_index) == (None, None, None)
    assert (rec.point_label, rec.kv_cache_estimate_bytes) == (None, None)
