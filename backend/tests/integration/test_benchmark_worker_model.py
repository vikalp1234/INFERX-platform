"""A benchmark job on the real model, measured in a real child process (needs the ml extra)."""

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_benchmark_jobs import poll, start

pytestmark = pytest.mark.model


def test_real_model_job_runs_in_a_worker_process():
    container = build_container(Settings(_env_file=None, env="test"))
    container.load_model.execute()
    try:
        with TestClient(create_app(container)) as client:
            job_id = start(
                client, prompt="The capital of France is", max_new_tokens=4, warmup_runs=1,
                measured_runs=2,
            ).json()["job_id"]  # fmt: skip
            final = poll(client, job_id, {"completed", "failed"}, timeout=300)
            assert final["status"] == "completed" and final["attempts"] == 1
            record = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()
            assert record["environment"]["execution"] == "worker_process"
            assert len(record["observations"]) == 2 and record["observations"][0]["ttft_ms"] > 0
    finally:
        container.shutdown(5.0)


def test_a_job_measures_in_the_servers_configured_precision():
    container = build_container(Settings(_env_file=None, env="test", model_precision="float16"))
    container.load_model.execute()
    try:
        with TestClient(create_app(container)) as client:
            job_id = start(
                client, prompt="The capital of France is", max_new_tokens=4, warmup_runs=0,
                measured_runs=1,
            ).json()["job_id"]  # fmt: skip
            final = poll(client, job_id, {"completed", "failed"}, timeout=300)
            assert final["status"] == "completed"
            env = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()["environment"]
            assert (env["precision"], env["resolved_dtype"]) == ("float16", "float16")
    finally:
        container.shutdown(5.0)
