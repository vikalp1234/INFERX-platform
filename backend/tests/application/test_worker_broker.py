import threading
import time

import pytest

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.worker_view import WorkerInfo
from app.application.services.worker_broker import BrokerConfig, WorkerBroker
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.domain.exceptions import (
    ModelMismatchError,
    OverloadedError,
    RequestCancelledError,
    StaleAttemptError,
    WorkerFailedError,
    WorkerNotFoundError,
    WorkerTimeoutError,
    WorkerUnavailableError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "BROKER-PROMPT-MARKER"
TASK = BenchmarkTask(f"{MARKER} hello", GenerationConfig(max_new_tokens=3), 1, 3, None)


def info(name="w1", model=SPEC.model_id, revision=SPEC.revision):
    return WorkerInfo(name, "fake", "1", model, revision)


def config(**over):
    base = dict(
        heartbeat_timeout_s=0.4,
        job_timeout_s=5.0,
        cancel_grace_s=0.3,
        claim_wait_s=0.2,
        max_workers=3,
        forget_after_s=0.6,
    )
    return BrokerConfig(**{**base, **over})


def make(**over):
    return WorkerBroker(config(**over), SPEC)


def real_record(task=TASK):
    execution = FakeModelExecution()
    execution.load(SPEC)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC).run(task)


class Attempt:
    """Runs broker.run_attempt in a thread and keeps what it returned or raised."""

    def __init__(self, broker, cancel=None, task=TASK):
        self.progress = []
        self.value = None
        self.error = None
        self.cancel = cancel or threading.Event()

        def body():
            try:
                self.value = broker.run_attempt(
                    task, self.cancel, lambda d, t: self.progress.append(d)
                )
            except Exception as exc:
                self.error = exc

        self.thread = threading.Thread(target=body, daemon=True)
        self.thread.start()

    def join(self, timeout=5.0):
        self.thread.join(timeout)
        assert not self.thread.is_alive(), "run_attempt did not finish"
        return self


def claim_soon(broker, worker_id, tries=20):
    for _ in range(tries):
        claimed = broker.claim(worker_id)
        if claimed is not None:
            return claimed
    raise AssertionError("no task was offered")


def test_register_rejects_another_model_or_revision():
    broker = make()
    for bad in (info(model="other/model"), info(revision="b" * 40)):
        with pytest.raises(ModelMismatchError) as caught:
            broker.register(bad)
        assert caught.value.code == "model_mismatch"
    assert broker.list_workers() == []


def test_register_beyond_the_cap_is_overloaded():
    broker = make(max_workers=2)
    broker.register(info("a"))
    broker.register(info("b"))
    with pytest.raises(OverloadedError):
        broker.register(info("c"))


def test_register_at_the_cap_evicts_a_lost_worker_instead_of_refusing():
    broker = make(max_workers=2, heartbeat_timeout_s=0.2, forget_after_s=60)
    broker.register(info("a"))
    broker.register(info("b"))
    time.sleep(0.3)  # both silent: lost, but not yet forgotten
    fresh = broker.register(info("c"))
    assert fresh.state == "idle"
    assert len(broker.list_workers()) == 2


def test_register_at_the_cap_never_evicts_a_live_worker():
    broker = make(max_workers=2, heartbeat_timeout_s=5.0)
    broker.register(info("a"))
    broker.register(info("b"))
    with pytest.raises(OverloadedError):
        broker.register(info("c"))


def test_run_attempt_without_an_idle_worker_waits_the_heartbeat_timeout_then_fails():
    broker = make()
    started = time.monotonic()
    with pytest.raises(WorkerUnavailableError):
        broker.run_attempt(TASK, threading.Event(), None)
    assert 0.3 <= time.monotonic() - started < 1.5
    assert broker.has_idle() is False


def test_a_second_attempt_while_one_is_in_progress_is_refused_at_once():
    broker = make()
    broker.register(info())
    first = Attempt(broker)
    time.sleep(0.1)
    with pytest.raises(WorkerUnavailableError):
        broker.run_attempt(TASK, threading.Event(), None)
    first.cancel.set()
    first.join()


def test_two_workers_race_one_task_and_exactly_one_gets_it():
    broker = make(claim_wait_s=0.6, heartbeat_timeout_s=3.0)
    a = broker.register(info("a")).worker_id
    b = broker.register(info("b")).worker_id
    attempt = Attempt(broker)
    got = {}

    def claim(name, worker_id):
        got[name] = broker.claim(worker_id)

    threads = [threading.Thread(target=claim, args=(n, w)) for n, w in (("a", a), ("b", b))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(3)
    winners = [n for n, c in got.items() if c is not None]
    assert len(winners) == 1
    winner = got[winners[0]]
    worker_id = a if winners[0] == "a" else b
    broker.submit_result(worker_id, winner.attempt_id, real_record())
    attempt.join()
    assert attempt.error is None and attempt.value.status == "completed"


def test_claim_returns_none_after_the_wait_and_while_draining():
    broker = make()
    worker_id = broker.register(info()).worker_id
    started = time.monotonic()
    assert broker.claim(worker_id) is None
    assert time.monotonic() - started >= 0.15
    broker.request_drain(worker_id)
    assert broker.claim(worker_id) is None
    assert broker.get_worker(worker_id).state == "draining"
    assert broker.has_idle() is False


def test_result_completes_the_attempt_and_marks_the_worker_idle_again():
    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    assert claimed.task.prompt == TASK.prompt  # the claim is the one place the prompt leaves
    assert broker.get_worker(worker_id).state == "busy"
    broker.submit_result(worker_id, claimed.attempt_id, real_record())
    attempt.join()
    view = broker.get_worker(worker_id)
    assert (view.state, view.jobs_completed, view.current_attempt_id) == ("idle", 1, None)
    assert attempt.value.status == "completed"


def test_progress_from_heartbeats_reaches_on_progress_and_never_goes_backwards():
    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    for done in (1, 3, 2):
        broker.heartbeat(worker_id, claimed.attempt_id, done)
        time.sleep(0.12)
    broker.submit_result(worker_id, claimed.attempt_id, real_record())
    attempt.join()
    assert attempt.progress == sorted(attempt.progress) and attempt.progress[-1] == 3


def test_silence_ends_the_attempt_with_a_retryable_timeout_and_marks_the_worker_lost():
    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claim_soon(broker, worker_id)
    attempt.join()
    assert isinstance(attempt.error, WorkerTimeoutError) and attempt.error.retryable is True
    view = broker.get_worker(worker_id)
    assert (
        view.state == "lost" and view.jobs_failed == 1 and view.last_error_code == "worker_timeout"
    )


def test_job_time_limit_is_a_non_retryable_timeout():
    broker = make(job_timeout_s=0.5, heartbeat_timeout_s=5.0)
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    deadline = time.monotonic() + 3
    while attempt.thread.is_alive() and time.monotonic() < deadline:
        broker.heartbeat(worker_id, claimed.attempt_id, 0)  # alive, but never finishing
        time.sleep(0.05)
    attempt.join()
    assert isinstance(attempt.error, WorkerTimeoutError) and attempt.error.retryable is False


def test_a_result_for_a_lost_or_finished_attempt_is_stale_and_changes_nothing():
    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    attempt.join()  # silence: the lease is lost
    with pytest.raises(StaleAttemptError):
        broker.submit_result(worker_id, claimed.attempt_id, real_record())
    with pytest.raises(StaleAttemptError):
        broker.heartbeat(worker_id, claimed.attempt_id, 1)
    assert broker.get_worker(worker_id).jobs_completed == 0
    second = Attempt(broker)  # a lost worker that makes contact again can take a new job
    again = claim_soon(broker, worker_id)
    broker.submit_result(worker_id, again.attempt_id, real_record())
    second.join()
    with pytest.raises(StaleAttemptError):  # finished attempts are stale too
        broker.submit_result(worker_id, again.attempt_id, real_record())


def test_a_new_attempt_gets_a_new_attempt_id():
    broker = make()
    worker_id = broker.register(info()).worker_id
    first = Attempt(broker)
    one = claim_soon(broker, worker_id)
    first.join()
    second = Attempt(broker)
    two = claim_soon(broker, worker_id)
    assert one.attempt_id != two.attempt_id
    with pytest.raises(StaleAttemptError):
        broker.submit_result(worker_id, one.attempt_id, real_record())
    broker.submit_result(worker_id, two.attempt_id, real_record())
    second.join()
    assert second.value.status == "completed"


def test_cancel_is_delivered_in_the_next_heartbeat_reply_and_a_partial_record_is_accepted():
    broker = make(heartbeat_timeout_s=5.0)
    worker_id = broker.register(info()).worker_id
    cancel = threading.Event()
    attempt = Attempt(broker, cancel)
    claimed = claim_soon(broker, worker_id)
    assert broker.heartbeat(worker_id, claimed.attempt_id, 0).cancel is False
    cancel.set()
    deadline = time.monotonic() + 2
    while not broker.heartbeat(worker_id, claimed.attempt_id, 0).cancel:
        assert time.monotonic() < deadline
        time.sleep(0.03)
    cancelled = threading.Event()
    cancelled.set()
    partial = MeasureBenchmark(_loaded_fake(), FakeEnvironmentProbe(), SPEC).run(TASK, cancelled)
    broker.submit_result(worker_id, claimed.attempt_id, partial)
    attempt.join()
    assert attempt.error is None and attempt.value.status == "cancelled"


def _loaded_fake():
    execution = FakeModelExecution()
    execution.load(SPEC)
    return execution


def test_cancel_that_is_ignored_past_the_grace_raises_cancelled_and_leaves_the_worker_lost():
    broker = make(heartbeat_timeout_s=5.0, cancel_grace_s=0.3)
    worker_id = broker.register(info()).worker_id
    cancel = threading.Event()
    attempt = Attempt(broker, cancel)
    claim_soon(broker, worker_id)
    cancel.set()
    attempt.join()
    assert isinstance(attempt.error, RequestCancelledError)
    assert broker.get_worker(worker_id).state == "lost"


def test_cancel_before_any_worker_claims_it_raises_cancelled():
    broker = make(heartbeat_timeout_s=5.0)
    broker.register(info())
    cancel = threading.Event()
    attempt = Attempt(broker, cancel)
    time.sleep(0.1)
    cancel.set()
    attempt.join()
    assert isinstance(attempt.error, RequestCancelledError)
    assert broker.has_idle() is True  # nobody was holding it


def test_nobody_claiming_in_time_is_a_retryable_timeout():
    broker = make(heartbeat_timeout_s=0.3, claim_wait_s=0.05)
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    for _ in range(3):  # contact keeps the worker idle but it never claims
        broker.touch(worker_id)
        time.sleep(0.1)
    attempt.join()
    assert isinstance(attempt.error, WorkerTimeoutError) and attempt.error.retryable is True


def test_worker_reported_error_raises_worker_failed_and_counts_it():
    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    broker.submit_error(worker_id, claimed.attempt_id, "model_load_failed")
    attempt.join()
    assert (
        isinstance(attempt.error, WorkerFailedError) and attempt.error.code == "model_load_failed"
    )
    view = broker.get_worker(worker_id)
    assert (view.state, view.jobs_failed, view.last_error_code) == ("idle", 1, "model_load_failed")


def test_release_hands_the_attempt_back_as_a_crash_like_loss():
    from app.domain.exceptions import WorkerCrashedError

    broker = make()
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    broker.release(worker_id, claimed.attempt_id)
    attempt.join()
    assert isinstance(attempt.error, WorkerCrashedError)
    assert broker.get_worker(worker_id).state == "idle"


def test_lost_worker_is_forgotten_after_the_configured_time_and_can_come_back_before_it():
    broker = make(heartbeat_timeout_s=0.2, forget_after_s=0.6)
    gone = broker.register(info("gone")).worker_id
    back = broker.register(info("back")).worker_id
    time.sleep(0.3)
    assert broker.get_worker(gone).state == "lost"
    assert broker.claim(back) is None  # contact: the worker comes back
    assert broker.get_worker(back).state == "idle"
    time.sleep(0.5)
    with pytest.raises(WorkerNotFoundError):
        broker.get_worker(gone)


def test_unknown_worker_is_not_found_and_deregister_removes_it():
    broker = make()
    with pytest.raises(WorkerNotFoundError):
        broker.claim("nope")
    worker_id = broker.register(info()).worker_id
    broker.deregister(worker_id)
    with pytest.raises(WorkerNotFoundError):
        broker.get_worker(worker_id)


def test_views_show_state_counters_and_never_a_prompt():
    broker = make()
    worker_id = broker.register(info("alpha")).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    view = broker.get_worker(worker_id)
    assert view.name == "alpha" and view.current_attempt_id == claimed.attempt_id
    assert MARKER not in repr(broker.list_workers())
    broker.submit_result(worker_id, claimed.attempt_id, real_record())
    attempt.join()


def test_a_worker_that_asks_for_work_while_holding_an_attempt_has_dropped_it():
    from app.domain.exceptions import WorkerCrashedError

    broker = make(heartbeat_timeout_s=5.0)
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claim_soon(broker, worker_id)
    assert broker.claim(worker_id) is None  # asking again means the first attempt was abandoned
    attempt.join()
    assert isinstance(attempt.error, WorkerCrashedError)


def test_current_task_and_require_idle():
    broker = make(heartbeat_timeout_s=5.0)
    with pytest.raises(WorkerUnavailableError):
        broker.require_idle()
    worker_id = broker.register(info()).worker_id
    broker.require_idle()
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    assert broker.current_task(worker_id, claimed.attempt_id).prompt == TASK.prompt
    with pytest.raises(StaleAttemptError):
        broker.current_task(worker_id, "0" * 32)
    broker.submit_result(worker_id, claimed.attempt_id, real_record())
    attempt.join()


def test_a_result_reports_its_run_count_as_progress_even_without_a_heartbeat():
    broker = make(heartbeat_timeout_s=5.0)
    worker_id = broker.register(info()).worker_id
    attempt = Attempt(broker)
    claimed = claim_soon(broker, worker_id)
    broker.submit_result(worker_id, claimed.attempt_id, real_record())  # no heartbeat before it
    attempt.join()
    assert attempt.progress and attempt.progress[-1] == 3
