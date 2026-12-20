import threading
import time
from datetime import UTC, datetime

import pytest

from app.application.dto.benchmark_job import JobView
from app.application.dto.limits import InputLimits
from app.application.request_context import request_id_var
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.services.resource_sampler import SAMPLER_THREAD_NAME, ResourceSampler
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    BenchmarkJobNotFoundError,
    InvalidBenchmarkConfigError,
    OverloadedError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.lifecycle import ModelState
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.fake_resource_probe import FakeResourceProbe
from tests.fakes.in_memory_benchmark_job_repository import InMemoryBenchmarkJobRepository
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
CONFIG = GenerationConfig(max_new_tokens=3)
T0 = datetime(2026, 12, 18, tzinfo=UTC)


def make(
    load=True,
    max_retained=20,
    sampler=None,
    metrics=None,
    job_repo=None,
    runner_hook=None,
    **fake_kwargs,
):
    fake = FakeModelExecution(**fake_kwargs)
    lifecycle = ModelLifecycleService(fake, SPEC)
    if load:
        lifecycle.load()
    gate = RequestGate(GateConfig(1, 0, 0.5))
    repo = InMemoryBenchmarkRepository()
    runner = RunBenchmark(
        fake,
        InputLimits(1000, 8),
        gate,
        lifecycle,
        repo,
        FakeEnvironmentProbe(),
        SPEC,
        sampler=sampler,
    )
    if runner_hook is not None:
        runner = runner_hook(runner)
    jobs = BenchmarkJobs(runner, max_retained, metrics=metrics, repository=job_repo)
    return jobs, fake, lifecycle, gate, repo


def wait_for(jobs, job_id, statuses, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = jobs.get(job_id)
        if view.status in statuses:
            return view
        time.sleep(0.005)
    raise AssertionError(f"job stuck in {jobs.get(job_id).status}")


def test_job_completes_with_progress_and_a_stored_record():
    jobs, _, lifecycle, gate, repo = make()
    view = jobs.start("hello", CONFIG, 1, 3, "j1")
    assert view.status in ("queued", "running", "completed") and view.total_runs == 3
    final = wait_for(jobs, view.job_id, {"completed"})
    assert final.completed_runs == 3 and final.benchmark_id is not None
    assert repo.get(final.benchmark_id).label == "j1"
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_second_start_while_active_is_overloaded_and_starts_no_second_thread():
    jobs, *_ = make(generate_delay_s=0.05)
    first = jobs.start("hello", CONFIG, 0, 4, None)
    before = threading.active_count()
    with pytest.raises(OverloadedError):
        jobs.start("hello", CONFIG, 0, 4, None)
    assert threading.active_count() == before
    jobs.cancel(first.job_id)
    wait_for(jobs, first.job_id, {"cancelled", "completed"})


def test_cancel_mid_run_stores_a_partial_cancelled_record_and_frees_everything():
    jobs, _, lifecycle, gate, repo = make(generate_delay_s=0.05)
    view = jobs.start("hello", CONFIG, 0, 20, None)
    deadline = time.monotonic() + 3
    while jobs.get(view.job_id).completed_runs < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    jobs.cancel(view.job_id)
    final = wait_for(jobs, view.job_id, {"cancelled"})
    record = repo.get(final.benchmark_id)
    assert record.status == "cancelled" and 2 <= len(record.observations) < 20
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_cancel_is_idempotent_after_completion_and_unknown_ids_are_404():
    jobs, *_ = make()
    view = jobs.start("hello", CONFIG, 0, 1, None)
    done = wait_for(jobs, view.job_id, {"completed"})
    assert jobs.cancel(view.job_id) == done
    with pytest.raises(BenchmarkJobNotFoundError):
        jobs.get("nope")
    with pytest.raises(BenchmarkJobNotFoundError):
        jobs.cancel("nope")


def test_old_finished_jobs_are_evicted():
    jobs, *_ = make(max_retained=3)
    ids = []
    for _ in range(5):
        v = jobs.start("hello", CONFIG, 0, 1, None)
        wait_for(jobs, v.job_id, {"completed"})
        ids.append(v.job_id)
    listed = [v.job_id for v in jobs.list()]
    assert listed == list(reversed(ids[-3:]))
    with pytest.raises(BenchmarkJobNotFoundError):
        jobs.get(ids[0])


def test_unloaded_model_ends_the_job_failed_without_a_record():
    jobs, _, _, _, repo = make(load=False)
    view = jobs.start("hello", CONFIG, 0, 1, None)
    final = wait_for(jobs, view.job_id, {"failed"})
    assert final.error_code == "model_not_loaded" and final.benchmark_id is None
    assert len(repo.list(10, 0)) == 0


def test_invalid_requests_fail_before_any_thread_starts():
    jobs, *_ = make()
    before = threading.active_count()
    with pytest.raises(InvalidBenchmarkConfigError):
        jobs.start("hello", CONFIG, 1, 201, None)
    with pytest.raises(InvalidBenchmarkConfigError):
        jobs.start("hello", CONFIG, 1, 3, "=bad")
    assert threading.active_count() == before
    assert jobs.list() == []


def test_cancel_all_and_wait_idle():
    jobs, *_ = make(generate_delay_s=0.05)
    view = jobs.start("hello", CONFIG, 0, 20, None)
    jobs.cancel_all()
    assert jobs.wait_idle(3.0)
    assert jobs.get(view.job_id).status == "cancelled"
    assert jobs.wait_idle(0.1)  # nothing active


def test_job_path_records_resources_and_leaves_no_sampler_thread():
    jobs, _, _, _, repo = make(sampler=ResourceSampler(FakeResourceProbe(), interval_ms=5000))
    view = jobs.start("hello", CONFIG, 1, 3, None)
    final = wait_for(jobs, view.job_id, {"completed"})
    record = repo.get(final.benchmark_id)
    assert record.resources is not None and record.resources.samples >= 2
    assert [t for t in threading.enumerate() if t.name == SAMPLER_THREAD_NAME] == []


def test_job_start_without_token_timings_raises_and_stores_nothing():
    from app.application.services.capability_guard import CapabilityGuard
    from app.domain.exceptions import UnsupportedCapabilityError
    from tests.application.test_capability_enforcement import Flagged

    fake = Flagged()
    lifecycle = ModelLifecycleService(fake, SPEC)
    lifecycle.load()
    repo = InMemoryBenchmarkRepository()
    runner = RunBenchmark(
        fake, InputLimits(1000, 8), RequestGate(GateConfig(1, 0, 0.5)), lifecycle, repo,
        FakeEnvironmentProbe(), SPEC, guard=CapabilityGuard(fake),
    )  # fmt: skip
    with pytest.raises(UnsupportedCapabilityError) as info:
        BenchmarkJobs(runner, 20).start("hello", CONFIG, 0, 1, None)
    assert info.value.names == ("token_timings",)
    assert repo.count() == 0


def start(jobs, **kw):
    args = dict(prompt="hello world", config=CONFIG, warmup_runs=1, measured_runs=3, label=None)
    return jobs.start(**{**args, **kw})


def test_job_states_are_written_to_the_repository():
    store = InMemoryBenchmarkJobRepository()
    jobs, *_ = make(job_repo=store)
    job_id = start(jobs).job_id
    wait_for(jobs, job_id, {"completed"})
    row = store.get(job_id)
    assert row.status == "completed" and row.completed_runs == 3 and row.finished_at is not None
    assert row.benchmark_id is not None


def test_get_and_list_show_jobs_from_a_previous_process():
    store = InMemoryBenchmarkJobRepository()
    first, *_ = make(job_repo=store)
    old_id = start(first).job_id
    wait_for(first, old_id, {"completed"})
    second, *_ = make(job_repo=store)
    assert second.get(old_id).status == "completed"
    assert [v.job_id for v in second.list()] == [old_id]


def test_recover_marks_orphans_interrupted():
    store = InMemoryBenchmarkJobRepository()
    store.add(JobView("o", "running", T0, None, 1, 3, None, None))
    jobs, *_ = make(job_repo=store)
    assert jobs.recover() == 1
    assert jobs.get("o").error_code == "interrupted"


def test_repository_failure_never_fails_the_job():
    jobs, *_ = make(job_repo=InMemoryBenchmarkJobRepository(fail=True))
    job_id = start(jobs).job_id
    assert wait_for(jobs, job_id, {"completed"}).completed_runs == 3
    assert jobs.recover() == 0


def test_runner_thread_sees_the_callers_request_id():
    seen = []

    class Spy:
        def __init__(self, inner):
            self.inner = inner

        def validate(self, *a):
            return self.inner.validate(*a)

        def execute(self, *a, **kw):
            seen.append(request_id_var.get())
            return self.inner.execute(*a, **kw)

    jobs, *_ = make(runner_hook=Spy)
    token = request_id_var.set("rid-123")
    try:
        job_id = start(jobs).job_id
    finally:
        request_id_var.reset(token)
    wait_for(jobs, job_id, {"completed"})
    assert seen == ["rid-123"]


def test_preflight_runs_before_a_job_exists_and_its_error_creates_no_job():
    from app.domain.exceptions import WorkerUnavailableError

    jobs, *_ = make()

    def refuse():
        raise WorkerUnavailableError("none")

    jobs._preflight = refuse
    with pytest.raises(WorkerUnavailableError):
        start(jobs)
    assert jobs.list() == []
