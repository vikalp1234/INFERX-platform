import logging
import threading
import time
from datetime import UTC, datetime

import pytest

from app.application.dto.limits import InputLimits
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.services.experiment_runs import ExperimentRuns
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.estimate_kv_cache import EstimateKvCache
from app.application.use_cases.experiment_catalog import ExperimentCatalog
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    ExperimentNotFoundError,
    ExperimentRunNotFoundError,
    InvalidExperimentError,
    ModelNotLoadedError,
    OverloadedError,
    PromptHashMismatchError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.inference.kv_cache import estimate_kv_cache
from app.domain.models.lifecycle import ModelState
from app.domain.models.model_spec import ModelSpec
from tests.contract.experiment_repository_contract import make_run
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "SECRET-PROMPT-MARKER"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class SpyRunner:
    """Delegates to the real RunBenchmark; lets a test act before/after each point."""

    def __init__(self, real):
        self.real = real
        self.calls = 0
        self.before = None
        self.after = None

    def validate(self, *args, **kwargs):
        return self.real.validate(*args, **kwargs)

    def execute(self, *args, **kwargs):
        index = self.calls
        self.calls += 1
        if self.before:
            self.before(index)
        record = self.real.execute(*args, **kwargs)
        if self.after:
            self.after(index, record)
        return record


class Env:
    def __init__(self, execution=None, load=True, max_prompt_chars=2000, guarded=False):
        self.execution = execution or FakeModelExecution()
        self.lifecycle = ModelLifecycleService(self.execution, SPEC)
        if load:
            self.lifecycle.load()
        self.gate = RequestGate(GateConfig(1, 0, 0.5))
        self.benchmarks = InMemoryBenchmarkRepository()
        self.experiments = InMemoryExperimentRepository()
        self.slot = ExclusiveJobSlot()
        limits = InputLimits(max_prompt_chars, 64)
        guard = CapabilityGuard(self.execution) if guarded else None
        real = RunBenchmark(
            self.execution, limits, self.gate, self.lifecycle, self.benchmarks,
            FakeEnvironmentProbe(), SPEC,
            id_factory=iter(f"b{i}" for i in range(1000)).__next__, guard=guard,
        )  # fmt: skip
        self.runner = SpyRunner(real)
        self.catalog = ExperimentCatalog(
            self.experiments, self.benchmarks, lambda i: self.runs.is_active(i), limits,
            clock=lambda: NOW, id_factory=iter(f"exp{i}" for i in range(100)).__next__,
        )  # fmt: skip
        self.runs = ExperimentRuns(
            self.catalog, self.experiments, self.runner, EstimateKvCache(self.execution),
            lambda text: self.execution.tokenize(text).count, limits, self.slot,
            clock=lambda: NOW, id_factory=iter(f"run{i}" for i in range(100)).__next__,
            guard=guard,
        )  # fmt: skip

    def repeat(self, prompt=f"{MARKER} hello world", measured=3, **over):
        args = {
            "name": "repeat-1", "question": "Stable?", "kind": "repeat", "warmup_runs": 0,
            "measured_runs": measured, "config": GenerationConfig(max_new_tokens=3),
            "prompt": prompt, "sweep_targets": None,
        }  # fmt: skip
        args.update(over)
        return self.catalog.create(**args)

    def sweep(self, targets=(16, 32, 64), measured=2, **over):
        args = {
            "name": "sweep-1", "question": "Context?", "kind": "context_sweep", "warmup_runs": 0,
            "measured_runs": measured, "config": None, "prompt": None,
            "sweep_targets": list(targets),
        }  # fmt: skip
        args.update(over)
        return self.catalog.create(**args)

    def wait(self, run_id, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            run = self.runs.get(run_id)
            if run.status != "running":
                return run
            time.sleep(0.005)
        raise AssertionError("run did not finish")

    def assert_idle(self):
        assert self.slot.held is False
        assert self.gate.running == 0
        assert self.lifecycle.state == ModelState.READY


@pytest.fixture
def env():
    return Env()


def test_repeat_run_stores_one_tagged_record_and_completes(env):
    e = env.repeat()
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    assert (run.status, run.points_planned, run.points_done) == ("running", 1, 0)
    done = env.wait(run.run_id)
    assert (done.status, done.points_done, done.error_code) == ("completed", 1, None)
    assert done.finished_at == NOW
    (rec,) = env.benchmarks.list_for_run(run.run_id)
    assert (rec.experiment_id, rec.experiment_run_id, rec.point_index) == (
        e.experiment_id,
        "run0",
        0,
    )
    assert (rec.point_label, rec.kv_cache_estimate_bytes) == ("repeat", None)
    assert rec.status == "completed" and len(rec.observations) == 3 and rec.label == "repeat-1"
    env.assert_idle()


def test_sweep_run_stores_ordered_points_with_observed_tokens_and_derived_kv(env):
    e = env.sweep()
    run = env.runs.start(e.experiment_id, None)
    assert run.points_planned == 3
    done = env.wait(run.run_id)
    assert (done.status, done.points_done) == ("completed", 3)
    records = env.benchmarks.list_for_run(run.run_id)
    assert [r.point_index for r in records] == [0, 1, 2]
    assert [r.point_label for r in records] == [
        "context=16 tokens", "context=32 tokens", "context=64 tokens",
    ]  # fmt: skip
    assert [r.prompt_tokens for r in records] == [16, 32, 64]
    for r in records:
        expected = estimate_kv_cache(env.execution.ARCHITECTURE, r.prompt_tokens + 16).bytes
        assert r.kv_cache_estimate_bytes == expected
        assert r.config["max_new_tokens"] == 16 and r.config["temperature"] == 0.0
    env.assert_idle()


def test_wrong_prompt_is_rejected_before_anything_starts(env, caplog):
    e = env.repeat()
    before = env.execution.calls.count("generate")
    with caplog.at_level(logging.DEBUG), pytest.raises(PromptHashMismatchError):
        env.runs.start(e.experiment_id, f"{MARKER} DIFFERENT")
    assert env.experiments.list_runs(e.experiment_id) == []
    assert env.execution.calls.count("generate") == before
    assert env.slot.held is False
    assert MARKER not in caplog.text


def test_prompt_rules_per_kind_and_unknown_experiment(env):
    r, s = env.repeat(), env.sweep()
    with pytest.raises(InvalidExperimentError):
        env.runs.start(r.experiment_id, None)
    with pytest.raises(InvalidExperimentError):
        env.runs.start(s.experiment_id, "some prompt")
    with pytest.raises(ExperimentNotFoundError):
        env.runs.start("nope", None)
    assert env.slot.held is False


def test_sweep_prompt_longer_than_the_character_limit_is_rejected_before_any_run():
    env = Env(max_prompt_chars=100)
    e = env.sweep(targets=(16, 256))
    with pytest.raises(InvalidExperimentError):
        env.runs.start(e.experiment_id, None)
    assert env.experiments.list_runs(e.experiment_id) == []
    assert "generate" not in env.execution.calls and env.slot.held is False


def test_sweep_start_without_a_loaded_model_is_model_not_loaded():
    env = Env(load=False)
    e = env.sweep()
    with pytest.raises(ModelNotLoadedError):
        env.runs.start(e.experiment_id, None)
    assert env.slot.held is False and env.experiments.list_runs(e.experiment_id) == []


def test_second_start_is_overloaded_and_exclusive_with_benchmark_jobs():
    env = Env(FakeModelExecution(generate_delay_s=0.05))
    e = env.repeat(measured=4)
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    with pytest.raises(OverloadedError):
        env.runs.start(e.experiment_id, f"{MARKER} hello world")
    jobs = BenchmarkJobs(env.runner.real, slot=env.slot)
    with pytest.raises(OverloadedError):
        jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 1, None)
    env.wait(run.run_id)
    job = jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 2, None)
    with pytest.raises(OverloadedError):
        env.runs.start(e.experiment_id, f"{MARKER} hello world")
    jobs.wait_idle(5)
    assert job.job_id


def test_cancel_before_the_first_generation_stores_a_partial_point_and_skips_the_rest(env):
    e = env.sweep()
    entered, release = threading.Event(), threading.Event()
    box = {}

    def before(index):
        if index == 0:
            entered.set()
            release.wait(5)

    env.runner.before = before
    run = env.runs.start(e.experiment_id, None)
    box["id"] = run.run_id
    assert entered.wait(5)
    env.runs.cancel(run.run_id)
    release.set()
    done = env.wait(run.run_id)
    assert (done.status, done.points_done) == ("cancelled", 0)
    (rec,) = env.benchmarks.list_for_run(run.run_id)
    assert rec.status == "cancelled" and len(rec.observations) == 0
    assert env.runner.calls == 1
    env.assert_idle()


def test_cancel_between_points_keeps_finished_points_and_runs_no_more(env):
    e = env.sweep()
    env.runner.after = lambda index, rec: (
        env.runs.cancel(rec.experiment_run_id) if index == 0 else None
    )
    run = env.runs.start(e.experiment_id, None)
    done = env.wait(run.run_id)
    assert (done.status, done.points_done) == ("cancelled", 1)
    (rec,) = env.benchmarks.list_for_run(run.run_id)
    assert rec.status == "completed" and env.runner.calls == 1
    env.assert_idle()


def test_cancel_mid_point_stores_the_partial_record():
    env = Env(FakeModelExecution(generate_delay_s=0.03))
    e = env.sweep(targets=(16, 32), measured=50)
    run = env.runs.start(e.experiment_id, None)
    deadline = time.monotonic() + 5
    while env.execution.calls.count("generate") < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    env.runs.cancel(run.run_id)
    done = env.wait(run.run_id)
    assert done.status == "cancelled"
    (rec,) = env.benchmarks.list_for_run(run.run_id)
    assert rec.status == "cancelled" and 0 < len(rec.observations) < 50
    env.assert_idle()


def test_a_failing_generation_stops_the_run_and_keeps_earlier_points():
    env = Env(FakeModelExecution(fail_generate_after=2))
    e = env.sweep(targets=(16, 32, 64), measured=2)
    run = env.runs.start(e.experiment_id, None)
    done = env.wait(run.run_id)
    assert (done.status, done.error_code, done.points_done) == ("failed", "inference_failed", 1)
    first, second = env.benchmarks.list_for_run(run.run_id)
    assert first.status == "completed" and second.status == "failed"
    assert env.runner.calls == 2
    env.assert_idle()


def test_model_unloaded_before_a_point_fails_the_run_with_model_not_loaded(env):
    e = env.sweep()

    def before(index):
        if index == 1:
            env.execution.unload()

    env.runner.before = before
    run = env.runs.start(e.experiment_id, None)
    done = env.wait(run.run_id)
    assert (done.status, done.error_code, done.points_done) == ("failed", "model_not_loaded", 1)
    assert env.slot.held is False and env.gate.running == 0


def test_recover_marks_orphaned_running_rows_and_does_not_block_new_runs(env):
    e = env.repeat()
    env.experiments.add_run(make_run("old", e.experiment_id))
    assert env.runs.recover() == 1
    old = env.experiments.get_run("old")
    assert (old.status, old.error_code) == ("failed", "interrupted")
    assert env.runs.is_active(e.experiment_id) is False
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    assert env.wait(run.run_id).status == "completed"


def test_is_active_get_list_and_unknown_run(env):
    e = env.repeat()
    assert env.runs.is_active(e.experiment_id) is False
    entered, release = threading.Event(), threading.Event()
    env.runner.before = lambda i: (entered.set(), release.wait(5))
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    assert entered.wait(5) and env.runs.is_active(e.experiment_id) is True
    assert env.runs.get(run.run_id).status == "running"
    assert [r.run_id for r in env.runs.list(e.experiment_id)] == [run.run_id]
    release.set()
    env.wait(run.run_id)
    deadline = time.monotonic() + 5
    while env.runs.is_active(e.experiment_id) and time.monotonic() < deadline:
        time.sleep(0.005)
    assert env.runs.is_active(e.experiment_id) is False
    with pytest.raises(ExperimentRunNotFoundError):
        env.runs.get("nope")
    with pytest.raises(ExperimentRunNotFoundError):
        env.runs.cancel("nope")


def test_cancel_all_and_wait_idle():
    env = Env(FakeModelExecution(generate_delay_s=0.03))
    e = env.sweep(targets=(16, 32), measured=50)
    run = env.runs.start(e.experiment_id, None)
    env.runs.cancel_all()
    assert env.runs.wait_idle(5) is True
    assert env.runs.get(run.run_id).status == "cancelled"


def test_no_run_thread_remains_and_prompt_text_never_leaks(env, caplog):
    e = env.repeat()
    with caplog.at_level(logging.DEBUG):
        run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
        env.wait(run.run_id)
        env.runs.wait_idle(5)
    deadline = time.monotonic() + 5
    while any(t.name == "inferx-experiment-run" for t in threading.enumerate()):
        assert time.monotonic() < deadline
        time.sleep(0.005)
    assert MARKER not in caplog.text
    assert MARKER not in repr(env.benchmarks.list(10, 0)) and MARKER not in repr(
        env.runs.get(run.run_id)
    )
    assert MARKER not in repr(env.experiments.list(10, 0))


def test_the_run_is_active_before_its_row_exists_so_a_delete_cannot_slip_in(env):
    e = env.repeat()
    seen = {}

    class Spying(InMemoryExperimentRepository):
        def add_run(self, run):
            seen["active_when_row_written"] = env.runs.is_active(e.experiment_id)
            super().add_run(run)

    spying = Spying()
    spying._experiments = env.experiments._experiments
    env.runs._experiments = spying
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    env.wait(run.run_id)
    assert seen["active_when_row_written"] is True


def test_a_failing_run_row_write_releases_the_slot_and_leaves_nothing_active(env):
    e = env.repeat()

    class Broken(InMemoryExperimentRepository):
        def add_run(self, run):
            raise RuntimeError("store down")

    broken = Broken()
    broken._experiments = env.experiments._experiments
    env.runs._experiments = broken
    with pytest.raises(RuntimeError):
        env.runs.start(e.experiment_id, f"{MARKER} hello world")
    assert env.slot.held is False and env.runs.is_active(e.experiment_id) is False


def test_list_active_is_empty_when_idle_then_holds_the_running_run_only(env):
    assert env.runs.list_active() == []
    e = env.repeat()
    entered, release = threading.Event(), threading.Event()
    env.runner.before = lambda i: (entered.set(), release.wait(5))
    run = env.runs.start(e.experiment_id, f"{MARKER} hello world")
    assert entered.wait(5)
    assert [r.run_id for r in env.runs.list_active()] == [run.run_id]
    release.set()
    env.wait(run.run_id)
    deadline = time.monotonic() + 5
    while env.runs.list_active() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert env.runs.list_active() == []


def test_start_on_an_engine_without_token_timings_creates_no_run():
    from app.domain.exceptions import UnsupportedCapabilityError
    from tests.application.test_capability_enforcement import Flagged

    env = Env(execution=Flagged(streaming=True), guarded=True)
    experiment = env.repeat()
    with pytest.raises(UnsupportedCapabilityError) as info:
        env.runs.start(experiment.experiment_id, f"{MARKER} hello world")
    assert info.value.names == ("token_timings",)
    assert env.experiments.list_runs(experiment.experiment_id) == []


def test_sweep_start_without_kv_estimate_creates_no_run():
    from app.domain.exceptions import UnsupportedCapabilityError
    from tests.application.test_capability_enforcement import Flagged

    env = Env(execution=Flagged(token_timings=True), guarded=True)
    experiment = env.sweep()
    with pytest.raises(UnsupportedCapabilityError) as info:
        env.runs.start(experiment.experiment_id, None)
    assert info.value.names == ("kv_cache_estimate",)
    assert env.experiments.list_runs(experiment.experiment_id) == []
