import multiprocessing
import threading
import time

import pytest

from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.application.dto.benchmark_task import BenchmarkTask
from app.domain.exceptions import (
    RequestCancelledError,
    WorkerCrashedError,
    WorkerFailedError,
    WorkerTimeoutError,
)
from app.domain.inference.generation import GenerationConfig
from tests.fakes import worker_targets as targets

TASK = BenchmarkTask("hello world", GenerationConfig(max_new_tokens=3), 1, 3, None)


def worker(target, heartbeat_timeout=20.0, job_timeout=60.0, grace=0.6):
    return SubprocessBenchmarkWorker(target, heartbeat_timeout, job_timeout, grace)


@pytest.fixture(autouse=True)
def no_child_left_behind():
    yield
    deadline = time.monotonic() + 5
    while multiprocessing.active_children() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert multiprocessing.active_children() == []


def test_success_returns_record_and_progress():
    seen = []
    record = worker(targets.normal).run(TASK, None, lambda d, t: seen.append((d, t)))
    assert record.status == "completed" and len(record.observations) == 3
    assert seen == [(1, 3), (2, 3), (3, 3)]
    assert record.prompt_sha256 is not None


def test_child_exit_raises_crashed():
    seen = []
    with pytest.raises(WorkerCrashedError):
        worker(targets.exits_mid_run).run(TASK, None, lambda d, t: seen.append(d))
    assert seen == [1]


def test_silence_raises_retryable_timeout_and_kills():
    started = time.monotonic()
    with pytest.raises(WorkerTimeoutError) as info:
        worker(targets.silent, heartbeat_timeout=1.0).run(TASK)
    assert info.value.retryable is True and time.monotonic() - started < 10


def test_job_limit_raises_non_retryable_timeout():
    with pytest.raises(WorkerTimeoutError) as info:
        worker(targets.stuck_ignores_cancel, job_timeout=1.5).run(TASK)
    assert info.value.retryable is False


def test_cooperative_cancel_returns_partial_cancelled_record():
    cancel = threading.Event()
    cancel.set()
    record = worker(targets.normal, grace=10.0).run(TASK, cancel)
    assert record.status == "cancelled" and len(record.observations) < 3


def test_ignored_cancel_is_killed_and_raises_cancelled():
    cancel = threading.Event()
    threading.Timer(1.0, cancel.set).start()
    started = time.monotonic()
    with pytest.raises(RequestCancelledError):
        worker(targets.stuck_ignores_cancel, grace=0.5).run(TASK, cancel)
    assert time.monotonic() - started < 8


def test_cancel_during_model_load_ends_cancelled_within_the_grace_period():
    cancel = threading.Event()
    cancel.set()
    started = time.monotonic()
    with pytest.raises(RequestCancelledError):
        worker(targets.slow_load, grace=0.5).run(TASK, cancel)
    assert time.monotonic() - started < 8


def test_cancel_during_a_short_model_load_returns_a_cancelled_record():
    cancel = threading.Event()
    cancel.set()
    record = worker(targets.short_load, grace=10.0).run(TASK, cancel)
    assert record.status == "cancelled" and record.observations == ()


def test_load_failure_raises_worker_failed_with_a_stable_code():
    with pytest.raises(WorkerFailedError) as info:
        worker(targets.load_fails).run(TASK)
    assert info.value.code == "model_load_failed"


def test_unpicklable_result_is_an_error_not_a_hang():
    started = time.monotonic()
    with pytest.raises(WorkerFailedError) as info:
        worker(targets.result_cannot_be_sent).run(TASK)
    assert info.value.code == "internal_error" and time.monotonic() - started < 15


def test_child_exits_when_the_parent_end_closes():
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=True)
    process = ctx.Process(target=targets.rare_heartbeat, args=(child,), daemon=True)
    process.start()
    child.close()
    parent.close()  # as if the API had died
    process.join(15)
    assert not process.is_alive()


def test_a_worker_reported_code_is_checked_before_it_reaches_the_job():
    from app.adapters.outbound.worker.subprocess_worker import safe_worker_code

    assert safe_worker_code("model_load_failed") == "model_load_failed"
    for bad in ("x" * 65, "has space", "Prompt: SECRET", "", "a;b", 7):
        assert safe_worker_code(bad) == "internal_error"
