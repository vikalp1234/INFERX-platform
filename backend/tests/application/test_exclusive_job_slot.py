import threading
import time

import pytest

from app.application.dto.limits import InputLimits
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import OverloadedError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)


def test_slot_acquire_release_and_idempotent_release():
    slot = ExclusiveJobSlot()
    assert slot.held is False
    assert slot.try_acquire() is True and slot.held is True
    assert slot.try_acquire() is False
    slot.release()
    slot.release()
    assert slot.held is False and slot.try_acquire() is True


def make_jobs(slot=None):
    fake = FakeModelExecution()
    lifecycle = ModelLifecycleService(fake, SPEC)
    lifecycle.load()
    runner = RunBenchmark(
        fake,
        InputLimits(1000, 8),
        RequestGate(GateConfig(1, 0, 0.5)),
        lifecycle,
        InMemoryBenchmarkRepository(),
        FakeEnvironmentProbe(),
        SPEC,
    )
    return BenchmarkJobs(runner, slot=slot)


def test_benchmark_jobs_refuse_to_start_while_the_shared_slot_is_held_and_start_no_thread():
    slot = ExclusiveJobSlot()
    jobs = make_jobs(slot)
    assert slot.try_acquire()
    before = threading.active_count()
    with pytest.raises(OverloadedError):
        jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 1, None)
    assert threading.active_count() == before


def test_benchmark_job_holds_the_shared_slot_and_releases_it_when_done():
    slot = ExclusiveJobSlot()
    jobs = make_jobs(slot)
    view = jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 2, None)
    assert slot.held or jobs.get(view.job_id).status == "completed"
    deadline = time.monotonic() + 5
    while jobs.get(view.job_id).status != "completed" and time.monotonic() < deadline:
        time.sleep(0.005)
    assert slot.held is False
    # as soon as the job reads completed, a new start must be admitted
    jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 1, None)


def test_validation_errors_do_not_leak_the_slot():
    slot = ExclusiveJobSlot()
    jobs = make_jobs(slot)
    with pytest.raises(Exception):  # noqa: B017 - any validation error
        jobs.start("", GenerationConfig(max_new_tokens=3), 0, 1, None)
    assert slot.held is False
