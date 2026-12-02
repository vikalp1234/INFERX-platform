import threading

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import MARKER, assert_error
from tests.fakes.fake_model_execution import FakeModelExecution

BODY = {"prompt": "hello world", "max_new_tokens": 3, "warmup_runs": 1, "measured_runs": 3}


def make_client(fake=None, loaded=True, repo=None, **settings):
    fake = fake or FakeModelExecution()
    container = build_container(
        Settings(_env_file=None, **settings), fake, benchmark_repository=repo
    )
    if loaded:
        container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), fake, container


def post(client, **overrides):
    return client.post("/v1/benchmarks", json={**BODY, **overrides})


def test_post_runs_benchmark_and_returns_record_without_text():
    client, fake, _ = make_client()
    with client:
        r = post(client, prompt=MARKER, label="smoke-1")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed" and body["label"] == "smoke-1"
    assert len(body["observations"]) == 3 and body["warmup_runs"] == 1
    assert body["observations"][0]["token_offsets_ns"] == [1_000_000, 2_000_000, 3_000_000]
    assert body["summaries"]["ttft_ms"]["n"] == 3 and body["summaries"]["ttft_ms"]["mean"] == 1.0
    assert body["source"] == "live" and body["limitations"] and body["environment"]["python"]
    assert MARKER not in r.text and "fake output" not in r.text
    assert fake.calls.count("generate") == 4


def test_list_get_delete_and_404_envelope():
    client, _, _ = make_client()
    with client:
        ids = [post(client).json()["benchmark_id"] for _ in range(3)]
        page = client.get("/v1/benchmarks", params={"limit": 2}).json()
        assert page["total"] == 3 and len(page["items"]) == 2 and page["limit"] == 2
        assert client.get(f"/v1/benchmarks/{ids[0]}").json()["benchmark_id"] == ids[0]
        assert client.delete(f"/v1/benchmarks/{ids[0]}").status_code == 204
        assert_error(client.get(f"/v1/benchmarks/{ids[0]}"), 404, "benchmark_not_found")
        assert_error(client.delete(f"/v1/benchmarks/{ids[0]}"), 404, "benchmark_not_found")


@pytest.mark.parametrize(
    "payload",
    [
        {"measured_runs": 0},
        {"measured_runs": 201},
        {"warmup_runs": -1},
        {"warmup_runs": 6},
        {"label": "=bad"},
        {"prompt": " "},
        {"max_new_tokens": 9999},
        {"measured_runs": "3"},
        {"bogus": 1},
        {"temperature": 0.0, "top_k": 5},
    ],
)
def test_validation_is_422_envelope(payload):
    client, fake, _ = make_client()
    with client:
        assert_error(post(client, **payload), 422, "invalid_request")
    assert "generate" not in fake.calls


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_list_bounds_are_422(params):
    client, _, _ = make_client()
    with client:
        assert_error(client.get("/v1/benchmarks", params=params), 422, "invalid_request")


def test_not_loaded_is_409_and_nothing_persisted():
    client, _, _ = make_client(loaded=False)
    with client:
        assert_error(post(client), 409, "model_not_loaded")
        assert client.get("/v1/benchmarks").json()["total"] == 0


def test_midrun_failure_returns_failed_record_200():
    client, _, _ = make_client(FakeModelExecution(fail_generate_after=3))
    with client:
        r = post(client, measured_runs=5)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "failed" and body["error_code"] == "inference_failed"
    assert len(body["observations"]) == 2


def test_compare_endpoint_with_warnings_and_unknown_id_404():
    client, _, _ = make_client()
    with client:
        a = post(client).json()["benchmark_id"]
        b = post(client, max_new_tokens=2).json()["benchmark_id"]
        body = client.get("/v1/benchmarks/compare", params={"a": a, "b": b}).json()
        assert {m["metric"] for m in body["metrics"]} == {
            "ttft_ms",
            "tpot_ms",
            "decode_tps",
            "total_ms",
        }
        assert any("config" in w for w in body["warnings"])
        assert body["a"] == a and body["b"] == b
        assert_error(
            client.get("/v1/benchmarks/compare", params={"a": a, "b": "zzz"}),
            404,
            "benchmark_not_found",
        )
        assert_error(client.get("/v1/benchmarks/compare", params={"a": a}), 422, "invalid_request")


def test_export_csv_headers_and_body():
    client, _, _ = make_client()
    with client:
        bid = post(client, label="smoke").json()["benchmark_id"]
        r = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == f'attachment; filename="benchmark-{bid}.csv"'
    lines = r.text.splitlines()
    assert lines[0].startswith("benchmark_id,index") and len(lines) == 4
    assert "smoke" not in r.text


def test_export_json_and_bad_format_422_and_404():
    client, _, _ = make_client()
    with client:
        bid = post(client).json()["benchmark_id"]
        doc = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "json"}).json()
        assert doc["benchmark_id"] == bid and doc["summaries"] and doc["limitations"]
        assert_error(
            client.get(f"/v1/benchmarks/{bid}/export", params={"format": "xml"}),
            422,
            "invalid_request",
        )
        assert_error(client.get("/v1/benchmarks/zzz/export"), 404, "benchmark_not_found")


class BlockingFake(FakeModelExecution):
    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def generate(self, prompt, config):
        self.entered.set()
        self.release.wait(5)
        return super().generate(prompt, config)


def test_unload_refused_and_second_benchmark_rejected_while_running():
    fake = BlockingFake()
    client, _, _ = make_client(fake, max_waiting_requests=0, model_control_enabled=True)
    result = {}
    with client:
        t = threading.Thread(
            target=lambda: result.update(r=post(client, warmup_runs=0, measured_runs=1))
        )
        t.start()
        assert fake.entered.wait(5)
        assert_error(client.post("/v1/model/unload"), 409, "model_busy")
        assert_error(post(client), 429, "overloaded")
        fake.release.set()
        t.join(5)
    assert result["r"].status_code == 200 and result["r"].json()["status"] == "completed"


def test_benchmarks_persist_across_app_restart(tmp_path):
    db = f"sqlite:///{tmp_path / 'persist.db'}"
    first, _, _ = make_client(database_url=db)
    with first:
        bid = post(first).json()["benchmark_id"]
    second, _, _ = make_client(database_url=db)
    with second:
        assert second.get(f"/v1/benchmarks/{bid}").json()["status"] == "completed"
