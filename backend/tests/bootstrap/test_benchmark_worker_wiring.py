import json
import logging
import multiprocessing
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_benchmark_jobs import poll, start
from tests.bootstrap.test_api_endpoints import MARKER
from tests.fakes import worker_targets as targets
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


def make(target, tmp_path=None, **settings):
    fake = FakeModelExecution()
    worker = SubprocessBenchmarkWorker(target, 20.0, 60.0, 1.0)
    container = build_container(
        Settings(_env_file=None, model_control_enabled=True, **settings),
        fake,
        benchmark_repository=InMemoryBenchmarkRepository(),
        benchmark_worker=worker,
    )
    container.load_model.execute()
    return TestClient(create_app(container)), container


def test_settings_defaults_and_validation():
    s = Settings(_env_file=None)
    assert (s.benchmark_execution, s.worker_heartbeat_s, s.worker_heartbeat_timeout_s) == (
        "process",
        2.0,
        30.0,
    )
    assert (s.worker_job_timeout_s, s.worker_max_attempts) == (1800.0, 2)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, worker_heartbeat_s=5, worker_heartbeat_timeout_s=5)
    assert Settings(_env_file=None, benchmark_execution="inline").benchmark_execution == "inline"


def test_a_worker_job_completes_in_a_child_process():
    client, _ = make(targets.normal)
    with client:
        body = start(client).json()
        final = poll(client, body["job_id"], {"completed"}, timeout=30)
        assert final["attempts"] == 1 and final["completed_runs"] == 3
        record = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()
        assert record["status"] == "completed" and len(record["observations"]) == 3


def test_api_stays_up_when_the_worker_crashes():
    client, _ = make(targets.exits_mid_run)
    with client:
        body = start(client).json()
        final = poll(client, body["job_id"], {"failed"}, timeout=40)
        assert (final["error_code"], final["attempts"], final["benchmark_id"]) == (
            "worker_crashed",
            2,
            None,
        )
        assert client.get("/health").status_code == 200
        assert (
            client.post("/v1/generate", json={"prompt": "hi", "max_new_tokens": 3}).status_code
            == 200
        )


def test_the_model_cannot_be_unloaded_while_a_worker_job_runs():
    client, container = make(targets.slow_normal)
    with client:
        job_id = start(client).json()["job_id"]
        poll(client, job_id, {"running"}, timeout=30)
        reply = client.post("/v1/model/unload")
        assert reply.status_code == 409 and reply.json()["error"]["code"] == "model_busy"
        poll(client, job_id, {"completed"}, timeout=40)


def test_prompt_marker_is_absent_from_database_logs_and_responses(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    db = tmp_path / "marker.db"
    fake = FakeModelExecution()
    container = build_container(
        Settings(_env_file=None, database_url=f"sqlite:///{db}"),
        fake,
        benchmark_worker=SubprocessBenchmarkWorker(targets.normal, 20.0, 60.0, 1.0),
    )
    container.load_model.execute()
    with TestClient(create_app(container)) as client:
        sent = start(client, prompt=f"{MARKER} private")
        final = poll(client, sent.json()["job_id"], {"completed"}, timeout=30)
        texts = [
            sent.text,
            json.dumps(final),
            client.get("/v1/benchmarks/jobs").text,
            client.get(f"/v1/benchmarks/{final['benchmark_id']}").text,
            client.get("/v1/observability/summary").text,
        ]
    on_disk = b"".join(p.read_bytes() for p in tmp_path.iterdir() if p.is_file())
    assert MARKER.encode() not in on_disk
    assert on_disk  # the scan is not vacuous: the job and the record were really stored
    assert all(MARKER not in t for t in texts) and MARKER not in caplog.text


def test_shutdown_leaves_no_worker_process():
    client, container = make(targets.slow_normal)
    with client:
        job_id = start(client).json()["job_id"]
        poll(client, job_id, {"running"}, timeout=30)
        # "running" is reported just before the worker is spawned, so wait for the process.
        deadline = time.monotonic() + 10
        while not multiprocessing.active_children() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert multiprocessing.active_children()
        container.shutdown(5.0)
    deadline = time.monotonic() + 10
    while multiprocessing.active_children() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert multiprocessing.active_children() == []
