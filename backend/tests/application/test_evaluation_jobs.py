import threading
import time

import pytest

from app.application.services.evaluation_jobs import EvaluationJobs
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.domain.exceptions import EvaluationJobNotFoundError, OverloadedError
from app.domain.models.lifecycle import ModelState
from tests.application.evaluation_fixtures import CONFIG, OUTPUT, dataset, make


def wait_for(jobs, job_id, statuses, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = jobs.get(job_id)
        if view.status in statuses:
            return view
        time.sleep(0.005)
    raise AssertionError(f"job stuck in {jobs.get(job_id).status}")


def jobs_for(max_retained=20, slot=None, **kw):
    runner, fake, lifecycle, gate, repo = make(**kw)
    return EvaluationJobs(runner, max_retained, slot=slot), fake, lifecycle, gate, repo


def test_job_completes_with_progress_and_a_stored_record():
    jobs, _, lifecycle, gate, repo = jobs_for()
    view = jobs.start(dataset(OUTPUT, OUTPUT, OUTPUT), "exact_match", CONFIG, "e1")
    assert view.total_items == 3
    final = wait_for(jobs, view.job_id, {"completed"})
    assert final.completed_items == 3 and final.evaluation_id is not None
    assert repo.get(final.evaluation_id).label == "e1"
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_second_start_while_active_is_overloaded_and_starts_no_thread():
    jobs, *_ = jobs_for(generate_delay_s=0.05)
    first = jobs.start(dataset("a", "b", "c", "d"), "exact_match", CONFIG, None)
    before = threading.active_count()
    with pytest.raises(OverloadedError):
        jobs.start(dataset("a"), "exact_match", CONFIG, None)
    assert threading.active_count() == before
    jobs.cancel(first.job_id)
    wait_for(jobs, first.job_id, {"cancelled", "completed"})


def test_cancel_mid_run_stores_partial_cancelled_record():
    jobs, _, lifecycle, gate, repo = jobs_for(generate_delay_s=0.05)
    view = jobs.start(dataset(*["a"] * 20), "exact_match", CONFIG, None)
    deadline = time.monotonic() + 3
    while jobs.get(view.job_id).completed_items < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    jobs.cancel(view.job_id)
    final = wait_for(jobs, view.job_id, {"cancelled"})
    record = repo.get(final.evaluation_id)
    assert record.status == "cancelled" and 2 <= len(record.items) < 20
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_cancel_is_idempotent_and_unknown_ids_raise():
    jobs, *_ = jobs_for()
    view = jobs.start(dataset("a"), "exact_match", CONFIG, None)
    done = wait_for(jobs, view.job_id, {"completed"})
    assert jobs.cancel(view.job_id) == done
    with pytest.raises(EvaluationJobNotFoundError):
        jobs.get("nope")
    with pytest.raises(EvaluationJobNotFoundError):
        jobs.cancel("nope")


def test_old_finished_jobs_are_evicted():
    jobs, *_ = jobs_for(max_retained=3)
    ids = []
    for _ in range(5):
        v = jobs.start(dataset("a"), "exact_match", CONFIG, None)
        wait_for(jobs, v.job_id, {"completed"})
        ids.append(v.job_id)
    assert [v.job_id for v in jobs.list()] == list(reversed(ids[-3:]))
    with pytest.raises(EvaluationJobNotFoundError):
        jobs.get(ids[0])


def test_unloaded_model_ends_the_job_failed_without_a_record():
    jobs, _, _, _, repo = jobs_for(load=False)
    view = jobs.start(dataset("a"), "exact_match", CONFIG, None)
    final = wait_for(jobs, view.job_id, {"failed"})
    assert final.error_code == "model_not_loaded" and final.evaluation_id is None
    assert repo.count() == 0


def test_shared_slot_blocks_start():
    slot = ExclusiveJobSlot()
    jobs, *_ = jobs_for(slot=slot)
    assert slot.try_acquire()
    with pytest.raises(OverloadedError, match="already running"):
        jobs.start(dataset("a"), "exact_match", CONFIG, None)


def test_invalid_requests_fail_before_any_thread_starts():
    jobs, *_ = jobs_for()
    before = threading.active_count()
    with pytest.raises(Exception, match="unknown evaluator"):
        jobs.start(dataset("a"), "regex", CONFIG, None)
    assert threading.active_count() == before and jobs.list() == []


def test_cancel_all_and_wait_idle():
    jobs, *_ = jobs_for(generate_delay_s=0.05)
    view = jobs.start(dataset(*["a"] * 20), "exact_match", CONFIG, None)
    jobs.cancel_all()
    assert jobs.wait_idle(3.0)
    assert jobs.get(view.job_id).status == "cancelled"
    assert jobs.wait_idle(0.1)
