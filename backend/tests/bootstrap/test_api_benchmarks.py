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


METHOD = "linear interpolation between order statistics (type 7)"


def test_five_runs_give_p50_and_insufficient_samples_for_p95_and_p99():
    client, _, _ = make_client()
    with client:
        body = post(client, measured_runs=5, prompt=MARKER).json()
    ttft = body["summaries"]["ttft_ms"]
    assert body["percentile_method"] == METHOD
    assert body["protocol_version"] == "inferx-bench-2" and body["prompt_chars"] == len(MARKER)
    assert len(body["prompt_sha256"]) == 64
    p = ttft["percentiles"]
    assert p["p50"] == {"value": 1.0, "n": 5, "required_n": 5, "reason": None}
    assert p["p95"] == {"value": None, "n": 5, "required_n": 20, "reason": "insufficient_samples"}
    assert p["p99"]["value"] is None and p["p99"]["required_n"] == 100
    assert ttft["outliers"] is None  # fewer than 8 samples
    # one-token style null metrics: TPOT has values for the 3-token fake, so check n is reported
    assert body["summaries"]["tpot_ms"]["percentiles"]["p50"]["n"] == 5
    assert MARKER not in str(body)


def test_25_runs_give_p95_and_100_runs_give_p99():
    client, _, _ = make_client()
    with client:
        r25 = post(client, measured_runs=25).json()["summaries"]["total_ms"]
        r100 = post(client, measured_runs=100).json()["summaries"]["total_ms"]
    assert r25["percentiles"]["p95"]["value"] == 4.0 and r25["percentiles"]["p99"]["value"] is None
    assert r25["outliers"] == 0
    assert all(r100["percentiles"][k]["value"] == 4.0 for k in ("p50", "p95", "p99"))


def test_legacy_record_loads_with_null_protocol_fields_and_still_has_percentiles():
    from datetime import UTC, datetime

    from app.domain.benchmarks.benchmark import LIMITATIONS, BenchmarkObservation, BenchmarkRecord
    from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

    repo = InMemoryBenchmarkRepository()
    repo.add(
        BenchmarkRecord(
            "old",
            datetime(2026, 11, 29, tzinfo=UTC),
            None,
            "completed",
            None,
            "m",
            "r",
            3,
            {"max_new_tokens": 3},
            1,
            6,
            tuple(BenchmarkObservation(i, 3, 1.0, 1.0, 1.0, 4.0, (1, 2, 3)) for i in range(6)),
            {"python": "3"},
            LIMITATIONS,
        )  # fmt: skip
    )
    client, _, _ = make_client(repo=repo)
    with client:
        body = client.get("/v1/benchmarks/old").json()
        export = client.get("/v1/benchmarks/old/export", params={"format": "json"}).json()
    assert (body["protocol_version"], body["prompt_sha256"], body["prompt_chars"]) == (
        None,
        None,
        None,
    )
    assert body["summaries"]["ttft_ms"]["percentiles"]["p50"]["value"] == 1.0
    assert export["protocol_version"] is None and export["percentile_method"] == METHOD


def test_json_export_has_the_new_fields_and_csv_is_unchanged():
    client, _, _ = make_client()
    with client:
        bid = post(client, measured_runs=5).json()["benchmark_id"]
        doc = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "json"}).json()
        csv_text = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "csv"}).text
    assert doc["protocol_version"] == "inferx-bench-2" and doc["percentile_method"] == METHOD
    assert doc["summaries"]["ttft_ms"]["percentiles"]["p50"]["value"] == 1.0
    assert csv_text.splitlines()[0] == (
        "benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms"
    )


def test_201_runs_is_422_and_200_is_accepted():
    client, _, _ = make_client()
    with client:
        assert_error(post(client, measured_runs=201), 422, "invalid_request")
        assert post(client, measured_runs=200, warmup_runs=0).status_code == 200


def test_prompt_marker_never_appears_in_logs(caplog):
    client, _, _ = make_client()
    with caplog.at_level("DEBUG"), client:
        post(client, prompt=MARKER)
    assert MARKER not in caplog.text


def test_new_run_returns_resources_and_old_records_return_null():
    from dataclasses import replace

    from tests.contract.benchmark_repository_contract import make_benchmark
    from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

    repo = InMemoryBenchmarkRepository()
    repo.add(replace(make_benchmark("old1"), protocol_version="inferx-bench-1"))
    repo.add(replace(make_benchmark("legacy", offset_s=1), protocol_version=None))
    client, _, _ = make_client(repo=repo, resource_sample_interval_ms=50)
    with client:
        fresh = post(client).json()
        old = client.get("/v1/benchmarks/old1").json()
        legacy = client.get("/v1/benchmarks/legacy").json()
        listed = client.get("/v1/benchmarks").json()["items"]
    res = fresh["resources"]
    assert set(res) == {
        "interval_ms", "samples", "process_cpu_percent_mean", "process_cpu_percent_max",
        "process_rss_mb_start", "process_rss_mb_max", "process_rss_mb_end",
        "system_cpu_percent_mean", "system_ram_total_mb", "system_ram_available_mb_min",
        "cpu_count", "gpu", "error",
    }  # fmt: skip
    assert res["interval_ms"] == 50 and res["samples"] >= 2 and res["gpu"] == "not captured"
    assert res["process_rss_mb_start"] > 0 and res["error"] is None
    assert round(res["process_rss_mb_max"], 1) == res["process_rss_mb_max"]
    assert old["resources"] is None and legacy["resources"] is None
    assert {i["benchmark_id"] for i in listed} >= {"old1", "legacy", fresh["benchmark_id"]}


def test_sampling_off_returns_null_resources_and_says_so():
    client, _, _ = make_client(resource_sample_interval_ms=0)
    with client:
        body = post(client).json()
    assert body["resources"] is None
    assert any("sampling was off" in line.lower() for line in body["limitations"])


def test_json_export_carries_resources_and_csv_header_is_unchanged():
    client, _, _ = make_client(resource_sample_interval_ms=50)
    with client:
        bid = post(client).json()["benchmark_id"]
        doc = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "json"}).json()
        csv_text = client.get(f"/v1/benchmarks/{bid}/export", params={"format": "csv"}).text
    assert doc["resources"]["samples"] >= 2 and doc["resources"]["gpu"] == "not captured"
    assert (
        csv_text.splitlines()[0]
        == "benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms"
    )
