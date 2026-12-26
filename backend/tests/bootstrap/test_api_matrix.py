import json
import logging
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from app.infrastructure.database.engine import build_engine
from tests.bootstrap.test_api_endpoints import assert_error
from tests.fakes import worker_targets as targets
from tests.fakes.fake_model_execution import FakeModelExecution

MARKER = "MATRIX-PROMPT-MARKER-5d27"
IDS = "918273"
BODY = {
    "prompt": "hello world",
    "max_new_tokens": 3,
    "warmup_runs": 1,
    "measured_runs": 5,
    "precisions": ["bfloat16", "float16"],
}


def make(target=targets.loads_task_precision, tmp_path=None, **settings):
    if tmp_path is None:
        from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
        from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository

        extra = {
            "benchmark_repository": InMemoryBenchmarkRepository(),
            "matrix_repository": InMemoryMatrixRepository(),
        }
    else:
        extra = {}
    container = build_container(
        Settings(_env_file=None, model_control_enabled=True, **settings),
        FakeModelExecution(),
        benchmark_worker=SubprocessBenchmarkWorker(target, 20.0, 60.0, 1.0),
        **extra,
    )
    container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), container


def poll(client, matrix_id, wanted, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/v1/benchmarks/matrix/{matrix_id}").json()
        if body["status"] in wanted:
            return body
        time.sleep(0.05)
    raise AssertionError(f"matrix never reached {wanted}: {body}")


def test_a_matrix_runs_every_variant_and_reports_agreement_and_speed():
    client, _ = make()
    with client:
        started = client.post("/v1/benchmarks/matrix", json=BODY)
        assert started.status_code == 202
        assert [v["precision"] for v in started.json()["variants"]] == [
            "float32", "bfloat16", "float16",
        ]  # fmt: skip
        body = poll(client, started.json()["matrix_id"], {"completed", "failed"})
    assert body["status"] == "completed"
    by = {v["precision"]: v for v in body["variants"]}
    assert by["float32"]["agreement"] is None and by["float32"]["speed"] is None
    for name in ("bfloat16", "float16"):
        v = by[name]
        assert v["status"] == "completed" and v["resolved_dtype"] == name
        assert v["agreement"]["exact_match"] is True and v["agreement"]["position_agreement"] == 1.0
        assert {m["metric"] for m in v["speed"]} == {"ttft_ms", "tpot_ms", "total_ms", "decode_tps"}
        record = client.get(f"/v1/benchmarks/{v['benchmark_id']}").json()
        assert record["environment"]["precision"] == name
    assert body["prompt_chars"] == len("hello world") and len(body["prompt_sha256"]) == 64
    assert set(body["config"]) >= {"max_new_tokens", "warmup_runs", "measured_runs"}


def test_matrices_are_listed_newest_first_and_can_be_cancelled():
    client, _ = make()
    with client:
        first = client.post("/v1/benchmarks/matrix", json=BODY).json()
        poll(client, first["matrix_id"], {"completed"})
        second = client.post("/v1/benchmarks/matrix", json={**BODY, "measured_runs": 200}).json()
        cancelled = client.post(f"/v1/benchmarks/matrix/{second['matrix_id']}/cancel")
        assert cancelled.status_code == 200
        final = poll(client, second["matrix_id"], {"cancelled", "completed"})
        listing = client.get("/v1/benchmarks/matrix").json()["items"]
    assert [m["matrix_id"] for m in listing][:2] == [second["matrix_id"], first["matrix_id"]]
    assert final["status"] in {"cancelled", "completed"}


@pytest.mark.parametrize(
    "change",
    [
        {"precisions": []},
        {"precisions": ["bfloat16", "bfloat16"]},
        {"precisions": ["float32"]},
        {"precisions": ["fp8"]},
        {"precisions": ["checkpoint", "bfloat16", "float16", "int8_dynamic", "float32"]},
        {"temperature": 0.7},
        {"seed": 4},
        {"top_k": 3},
        {"measured_runs": 201},
    ],
)
def test_bad_requests_are_422_before_anything_runs(change):
    client, container = make()
    with client:
        assert_error(
            client.post("/v1/benchmarks/matrix", json={**BODY, **change}), 422, "invalid_request"
        )
        assert client.get("/v1/benchmarks/matrix").json()["items"] == []


def test_unknown_matrix_is_404_and_routes_are_not_captured_by_the_benchmark_id_route():
    client, _ = make()
    with client:
        assert_error(client.get("/v1/benchmarks/matrix/nope"), 404, "matrix_not_found")
        assert_error(client.post("/v1/benchmarks/matrix/nope/cancel"), 404, "matrix_not_found")
        assert client.get("/v1/benchmarks/matrix").status_code == 200


def test_a_second_matrix_while_one_runs_is_429():
    client, _ = make()
    with client:
        first = client.post("/v1/benchmarks/matrix", json={**BODY, "measured_runs": 200}).json()
        assert_error(client.post("/v1/benchmarks/matrix", json=BODY), 429, "overloaded")
        client.post(f"/v1/benchmarks/matrix/{first['matrix_id']}/cancel")
        poll(client, first["matrix_id"], {"cancelled", "completed"})


@pytest.mark.parametrize("mode", ["inline"])
def test_matrices_are_unavailable_without_a_worker_process(mode):
    container = build_container(
        Settings(_env_file=None, benchmark_execution=mode),
        FakeModelExecution(),
    )
    container.load_model.execute()
    with TestClient(create_app(container), raise_server_exceptions=False) as client:
        assert_error(client.post("/v1/benchmarks/matrix", json=BODY), 422, "matrix_unavailable")


def test_remote_mode_refuses_a_matrix():
    container = build_container(
        Settings(
            _env_file=None, benchmark_execution="remote", worker_token="x" * 40,
        ),
        FakeModelExecution(),
    )  # fmt: skip
    with TestClient(create_app(container), raise_server_exceptions=False) as client:
        assert_error(client.post("/v1/benchmarks/matrix", json=BODY), 422, "matrix_unavailable")


def test_the_model_status_lists_the_engines_precisions():
    client, _ = make()
    with client:
        engine = client.get("/v1/model").json()["engine"]
    assert "float32" in engine["precisions"] and "int8_dynamic" in engine["precisions"]


def test_startup_marks_a_previous_process_matrix_interrupted(tmp_path):
    from tests.contract.matrix_repository_contract import matrix
    from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository

    repo = InMemoryMatrixRepository()
    repo.save(matrix("stale", "running"))
    container = build_container(
        Settings(_env_file=None),
        FakeModelExecution(),
        benchmark_worker=SubprocessBenchmarkWorker(targets.loads_task_precision, 20, 60, 1.0),
        matrix_repository=repo,
    )
    with TestClient(create_app(container)) as client:
        body = client.get("/v1/benchmarks/matrix/stale").json()
    assert body["status"] == "failed" and body["error_code"] == "interrupted"


def test_a_marker_prompt_and_its_output_ids_leave_no_trace(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    client, container = make(targets.distinctive_ids, tmp_path)
    with client:
        started = client.post("/v1/benchmarks/matrix", json={**BODY, "prompt": MARKER}).json()
        done = poll(client, started["matrix_id"], {"completed", "failed"})
        texts = [
            json.dumps(done),
            client.get("/v1/benchmarks/matrix").text,
            client.get("/v1/observability/summary").text,
            client.get("/v1/observability/events").text,
            client.get("/v1/benchmarks").text,
        ]
        record_ids = [v["benchmark_id"] for v in done["variants"] if v["benchmark_id"]]
        texts += [client.get(f"/v1/benchmarks/{i}").text for i in record_ids]
    assert done["status"] == "completed" and record_ids
    engine = build_engine(f"sqlite:///{tmp_path / 'inferx-test.db'}")
    dump = []
    with engine.connect() as conn:
        for table in inspect(engine).get_table_names():
            dump.append(repr(conn.execute(text(f'SELECT * FROM "{table}"')).fetchall()))  # noqa: S608
    engine.dispose()
    everything = " ".join(texts) + caplog.text + " ".join(dump)
    assert MARKER not in everything
    assert IDS not in everything
    assert "benchmark_matrices" in " ".join(
        inspect(build_engine(f"sqlite:///{tmp_path / 'inferx-test.db'}")).get_table_names()
    )


def test_a_finished_matrix_can_be_deleted_over_the_api():
    client, _ = make()
    with client:
        first = client.post("/v1/benchmarks/matrix", json={**BODY, "measured_runs": 200}).json()
        url = f"/v1/benchmarks/matrix/{first['matrix_id']}"
        assert_error(client.delete(url), 409, "matrix_running")
        client.post(f"{url}/cancel")
        poll(client, first["matrix_id"], {"cancelled", "completed"})
        assert client.delete(url).status_code == 204
        assert_error(client.get(url), 404, "matrix_not_found")
        assert_error(client.delete(url), 404, "matrix_not_found")


def test_the_single_matrix_response_carries_medians_and_the_length_flag():
    client, _ = make()
    with client:
        started = client.post("/v1/benchmarks/matrix", json=BODY).json()
        body = poll(client, started["matrix_id"], {"completed"})
    by = {v["precision"]: v for v in body["variants"]}
    assert set(by["float32"]["medians"]) == {"ttft_ms", "tpot_ms", "total_ms", "decode_tps"}
    assert by["float32"]["lengths_differ"] is None
    assert by["bfloat16"]["lengths_differ"] is False
