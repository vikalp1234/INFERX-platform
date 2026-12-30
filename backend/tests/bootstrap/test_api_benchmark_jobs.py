import time

from tests.bootstrap.test_api_benchmarks import BODY
from tests.bootstrap.test_api_benchmarks import make_client as _make_client
from tests.bootstrap.test_api_endpoints import MARKER, assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


def make_client(fake=None, **kwargs):
    return _make_client(fake, repo=InMemoryBenchmarkRepository(), **kwargs)


def start(client, **overrides):
    return client.post("/v1/benchmarks/jobs", json={**BODY, **overrides})


def poll(client, job_id, statuses, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/v1/benchmarks/jobs/{job_id}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.01)
    raise AssertionError(body)


def test_start_returns_202_without_text_and_polls_to_completed():
    client, _, _ = make_client()
    response = start(client, prompt=f"{MARKER} hi")
    assert response.status_code == 202
    body = response.json()
    assert set(body) == {
        "job_id",
        "status",
        "created_at",
        "label",
        "completed_runs",
        "total_runs",
        "benchmark_id",
        "error_code",
        "attempts",
    }
    assert MARKER not in response.text
    final = poll(client, body["job_id"], {"completed"})
    assert final["completed_runs"] == 3
    record = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()
    assert record["status"] == "completed"
    listing = client.get("/v1/benchmarks/jobs").json()
    assert [j["job_id"] for j in listing["items"]] == [body["job_id"]]


def test_cancel_endpoint_stops_the_job_and_keeps_partial_results():
    client, _, container = make_client(FakeModelExecution(generate_delay_s=0.05))
    job = start(client, measured_runs=20).json()
    time.sleep(0.2)
    cancelled = client.post(f"/v1/benchmarks/jobs/{job['job_id']}/cancel")
    assert cancelled.status_code == 200
    final = poll(client, job["job_id"], {"cancelled"})
    record = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()
    assert record["status"] == "cancelled" and 0 < len(record["observations"]) < 20
    assert container.gate.running == 0
    assert client.get("/v1/model").json()["state"] == "ready"


def test_second_start_while_running_is_429_and_errors_use_the_envelope():
    client, _, _ = make_client(FakeModelExecution(generate_delay_s=0.05))
    first = start(client, measured_runs=20).json()
    assert_error(start(client), 429, "overloaded")
    assert_error(client.get("/v1/benchmarks/jobs/nope"), 404, "benchmark_job_not_found")
    assert_error(client.post("/v1/benchmarks/jobs/nope/cancel"), 404, "benchmark_job_not_found")
    assert_error(start(client, measured_runs=201), 422, "invalid_request")
    client.post(f"/v1/benchmarks/jobs/{first['job_id']}/cancel")
    poll(client, first["job_id"], {"cancelled"})


def test_jobs_routes_are_not_captured_by_the_benchmark_id_route():
    client, _, _ = make_client()
    assert client.get("/v1/benchmarks/jobs").status_code == 200
    assert_error(client.get("/v1/benchmarks/missing"), 404, "benchmark_not_found")


def test_job_logs_and_responses_never_contain_prompt_text(caplog):
    client, _, _ = make_client()
    with caplog.at_level("DEBUG"):
        job = start(client, prompt=f"{MARKER} hi").json()
        final = poll(client, job["job_id"], {"completed"})
    assert MARKER not in caplog.text
    assert MARKER not in client.get("/v1/benchmarks/jobs").text
    assert MARKER not in str(final)


def test_job_endpoint_accepts_200_runs_and_rejects_201_before_any_thread(monkeypatch):
    import threading

    client, _, _ = make_client(FakeModelExecution(generate_delay_s=0.01))
    # Watch for the job's own thread: the process-wide count also moves with the server's pool.
    started: list[str] = []
    real_start = threading.Thread.start

    def recording_start(thread):
        started.append(thread.name)
        real_start(thread)

    monkeypatch.setattr(threading.Thread, "start", recording_start)
    assert_error(start(client, measured_runs=201), 422, "invalid_request")
    assert "inferx-benchmark-job" not in started
    job = start(client, measured_runs=200, warmup_runs=0).json()
    assert "inferx-benchmark-job" in started
    client.post(f"/v1/benchmarks/jobs/{job['job_id']}/cancel")
    poll(client, job["job_id"], {"cancelled", "completed"})


def test_startup_marks_a_previous_process_job_interrupted_and_keeps_it_visible(tmp_path):
    from datetime import UTC, datetime

    from app.application.dto.benchmark_job import JobView
    from tests.fakes.in_memory_benchmark_job_repository import InMemoryBenchmarkJobRepository

    store = InMemoryBenchmarkJobRepository()
    store.add(JobView("old", "running", datetime(2026, 12, 18, tzinfo=UTC), None, 1, 3, None, None))
    from fastapi.testclient import TestClient

    from app.bootstrap.app_factory import create_app
    from app.bootstrap.container import build_container
    from app.infrastructure.config.settings import Settings

    container = build_container(
        Settings(_env_file=None, db_auto_migrate=False),
        FakeModelExecution(),
        benchmark_repository=InMemoryBenchmarkRepository(),
        benchmark_job_repository=store,
    )
    with TestClient(create_app(container)) as client:
        body = client.get("/v1/benchmarks/jobs/old").json()
        assert (body["status"], body["error_code"]) == ("failed", "interrupted")
        assert [j["job_id"] for j in client.get("/v1/benchmarks/jobs").json()["items"]] == ["old"]
