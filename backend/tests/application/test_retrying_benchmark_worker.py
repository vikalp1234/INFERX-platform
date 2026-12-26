import logging
import threading
import time

import pytest

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.limits import InputLimits
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.services.retrying_benchmark_worker import RetryingBenchmarkWorker
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    RequestCancelledError,
    WorkerCrashedError,
    WorkerFailedError,
    WorkerTimeoutError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.recording_metrics import RecordingMetrics

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
CONFIG = GenerationConfig(max_new_tokens=3)
TASK = BenchmarkTask("hello world", CONFIG, 1, 3, None)


class Scripted:
    """Inner worker: each call plays the next step (an exception to raise or 'ok')."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = 0
        self.real = MeasureBenchmark(FakeModelExecution(), FakeEnvironmentProbe(), SPEC)
        self.real._execution.load(SPEC)

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        self.calls += 1
        step = self.steps.pop(0)
        if step == "partial":  # report progress, then die: samples must not carry over
            on_progress(1, task.measured_runs)
            raise WorkerCrashedError("worker exited")
        if isinstance(step, Exception):
            raise step
        return self.real.run(task, cancel, on_progress)


def retrying(inner, metrics=None, attempts=2):
    return RetryingBenchmarkWorker(inner, attempts, metrics)


def test_crash_then_success_returns_one_record():
    inner = Scripted(WorkerCrashedError("x"), "ok")
    seen = []
    record = retrying(inner).run(TASK, None, None, seen.append)
    assert seen == [1, 2] and inner.calls == 2 and record.status == "completed"


def test_crashes_exhaust_the_attempts():
    inner = Scripted(WorkerCrashedError("x"), WorkerCrashedError("x"))
    with pytest.raises(WorkerCrashedError):
        retrying(inner).run(TASK)
    assert inner.calls == 2


def test_heartbeat_timeout_is_retried_but_the_job_time_limit_is_not():
    inner = Scripted(WorkerTimeoutError("silent", retryable=True), "ok")
    assert retrying(inner).run(TASK).status == "completed"
    inner = Scripted(WorkerTimeoutError("too long", retryable=False), "ok")
    with pytest.raises(WorkerTimeoutError):
        retrying(inner).run(TASK)
    assert inner.calls == 1


@pytest.mark.parametrize(
    "error", [WorkerFailedError("model_load_failed"), RequestCancelledError("c")]
)
def test_reported_error_and_cancel_are_not_retried(error):
    inner = Scripted(error, "ok")
    with pytest.raises(type(error)):
        retrying(inner).run(TASK)
    assert inner.calls == 1


def test_no_retry_once_cancel_is_set():
    cancel = threading.Event()
    inner = Scripted(WorkerCrashedError("x"), "ok")
    cancel.set()
    with pytest.raises(RequestCancelledError):
        retrying(inner).run(TASK, cancel)
    assert inner.calls == 1


def test_attempt_outcomes_are_counted():
    metrics = RecordingMetrics()
    retrying(Scripted(WorkerCrashedError("x"), "ok"), metrics).run(TASK)
    assert metrics.count("worker_attempts_total", outcome="crashed") == 1
    assert metrics.count("worker_attempts_total", outcome="completed") == 1


def make_jobs(inner):
    execution = FakeModelExecution()
    lifecycle = ModelLifecycleService(execution, SPEC)
    lifecycle.load()
    runner = RunBenchmark(
        execution,
        InputLimits(1000, 8),
        RequestGate(GateConfig(1, 0, 0.5)),
        lifecycle,
        repo := InMemoryBenchmarkRepository(),
        FakeEnvironmentProbe(),
        SPEC,
        measurer=retrying(inner),
    )
    return BenchmarkJobs(runner), repo


def wait(jobs, job_id, statuses):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        view = jobs.get(job_id)
        if view.status in statuses:
            return view
        time.sleep(0.005)
    raise AssertionError(jobs.get(job_id))


def start(jobs):
    return jobs.start("hello world", CONFIG, 1, 3, None).job_id


def test_retry_resets_progress_and_records_attempts():
    jobs, repo = make_jobs(Scripted("partial", "ok"))
    view = wait(jobs, start(jobs), {"completed"})
    assert view.attempts == 2 and view.completed_runs == 3
    assert repo.count() == 1


def test_crashed_job_stores_no_record():
    jobs, repo = make_jobs(Scripted(WorkerCrashedError("x"), WorkerCrashedError("x")))
    view = wait(jobs, start(jobs), {"failed"})
    assert (view.error_code, view.attempts, view.benchmark_id) == ("worker_crashed", 2, None)
    assert repo.count() == 0


def test_a_failed_attempt_is_logged_with_its_number_and_type_only(caplog):
    caplog.set_level(logging.WARNING)
    retrying(Scripted(WorkerCrashedError("secret detail"), "ok")).run(TASK)
    [record] = [r for r in caplog.records if r.getMessage() == "worker_attempt_failed"]
    assert (record.attempt, record.error_type) == (1, "WorkerCrashedError")
    assert "secret detail" not in caplog.text
