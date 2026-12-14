import threading
import time
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.domain.inference.generation import GenerationConfig
from app.domain.models.lifecycle import ModelState
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository
from tests.fakes.in_memory_run_repository import InMemoryRunRepository

CONFIG = GenerationConfig(max_new_tokens=40)


def make(fake=None, **settings):
    fake = fake or FakeModelExecution(delay_s=0.05, n_pieces=60)
    runs = InMemoryRunRepository()
    benches = InMemoryBenchmarkRepository()
    container = build_container(
        Settings(_env_file=None, **settings),
        fake,
        run_repository=runs,
        benchmark_repository=benches,
        experiment_repository=InMemoryExperimentRepository(),
    )
    container.load_model.execute()
    return container, fake, runs, benches


def drain_in_thread(items):
    result: list[object] = []

    def run():
        try:
            result.append(list(items))
        except Exception as exc:
            result.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, result


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.005)
    return predicate()


def test_shutdown_cancels_an_active_stream_and_a_job_and_unloads_the_model():
    container, fake, runs, benches = make()
    stream = container.stream_generation.execute("hello", CONFIG)
    thread, _ = drain_in_thread(stream)
    assert wait_until(lambda: container.gate.running == 1)
    job = container.benchmark_jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 5, None)
    assert wait_until(lambda: container.gate.waiting == 1)  # the job queues behind the stream
    started = time.monotonic()
    container.shutdown(grace_s=3.0)
    assert time.monotonic() - started < 3.0
    thread.join(2)
    assert container.benchmark_jobs.get(job.job_id).status == "cancelled"
    assert any(r.status == "cancelled" for r in runs.list(100, 0, None))
    assert not fake.is_loaded()
    assert container.lifecycle.state is ModelState.UNLOADED


def test_shutdown_cancels_a_running_job_and_stores_its_cancelled_record():
    container, fake, _, benches = make(FakeModelExecution(generate_delay_s=0.05))
    job = container.benchmark_jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 20, None)
    assert wait_until(lambda: container.benchmark_jobs.get(job.job_id).completed_runs >= 1)
    container.shutdown(grace_s=3.0)
    final = container.benchmark_jobs.get(job.job_id)
    assert final.status == "cancelled"
    assert benches.get(final.benchmark_id).status == "cancelled"
    assert not fake.is_loaded()


def test_shutdown_never_exceeds_the_grace_period_when_work_ignores_cancel():
    container, fake, _, _ = make(FakeModelExecution(generate_delay_s=3.0))
    container.benchmark_jobs.start("hello", GenerationConfig(max_new_tokens=3), 0, 2, None)
    time.sleep(0.2)
    started = time.monotonic()
    container.shutdown(grace_s=0.5)
    assert time.monotonic() - started < 1.5
    assert container.lifecycle.state is ModelState.BUSY  # still busy: not unloaded under it


def test_shutdown_with_no_work_unloads_and_disposes_and_is_safe_twice():
    container, fake, _, _ = make()
    container.dispose = Mock()
    container.shutdown(grace_s=1.0)
    container.shutdown(grace_s=1.0)
    assert not fake.is_loaded()
    assert container.dispose.call_count >= 1


def test_an_unload_failure_during_shutdown_is_swallowed():
    container, fake, _, _ = make()
    fake.unload = Mock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]
    container.shutdown(grace_s=1.0)  # must not raise


def test_lifespan_runs_shutdown_when_the_app_stops():
    container, fake, _, _ = make(model_control_enabled=True)
    with TestClient(create_app(container)) as client:
        assert client.get("/v1/model").json()["state"] == "ready"
    assert not fake.is_loaded()


def test_shutdown_cancels_a_running_experiment_and_keeps_its_partial_point():
    container, fake, runs, benches = make(FakeModelExecution(generate_delay_s=0.03))
    exp = container.experiment_catalog.create(
        "sweep-1", "Context cost?", "context_sweep", 0, 60, None, None, [16, 32]
    )
    run = container.experiment_runs.start(exp.experiment_id, None)
    assert wait_until(lambda: fake.calls.count("generate") >= 2)
    container.shutdown(grace_s=3)
    assert container.experiment_runs.get(run.run_id).status == "cancelled"
    (record,) = benches.list_for_run(run.run_id)
    assert record.status == "cancelled" and len(record.observations) > 0
