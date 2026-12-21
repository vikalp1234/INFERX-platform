import logging

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.application.regression_fixtures import MARKER, record
from tests.bootstrap.test_api_endpoints import assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_baseline_repository import InMemoryBaselineRepository
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

NAMES = {"ttft_ms", "tpot_ms", "total_ms", "decode_tps"}


def make(*records):
    repo = InMemoryBenchmarkRepository()
    for r in records:
        repo.add(r)
    container = build_container(
        Settings(_env_file=None),
        FakeModelExecution(),
        benchmark_repository=repo,
        baseline_repository=InMemoryBaselineRepository(),
    )
    return TestClient(create_app(container), raise_server_exceptions=False), repo


def test_baseline_lifecycle():
    client, _ = make(record("b1"), record("b2", seed=2))
    assert client.get("/v1/benchmarks/baselines").json() == {"items": []}
    saved = client.put("/v1/benchmarks/baselines/main", json={"benchmark_id": "b1"})
    assert saved.status_code == 200
    assert set(saved.json()) == {"name", "benchmark_id", "created_at"}
    client.put("/v1/benchmarks/baselines/main", json={"benchmark_id": "b2"})
    assert client.get("/v1/benchmarks/baselines/main").json()["benchmark_id"] == "b2"
    assert [i["name"] for i in client.get("/v1/benchmarks/baselines").json()["items"]] == ["main"]
    assert client.delete("/v1/benchmarks/baselines/main").status_code == 204
    assert_error(client.get("/v1/benchmarks/baselines/main"), 404, "baseline_not_found")
    assert_error(client.delete("/v1/benchmarks/baselines/main"), 404, "baseline_not_found")


def test_baseline_errors():
    client, _ = make(record("ok"), record("bad", status="failed"))
    put = client.put
    assert_error(
        put("/v1/benchmarks/baselines/x", json={"benchmark_id": "no"}), 404, "benchmark_not_found"
    )
    assert_error(
        put("/v1/benchmarks/baselines/x", json={"benchmark_id": "bad"}),
        422,
        "benchmark_not_completed",
    )
    assert_error(
        put("/v1/benchmarks/baselines/-x", json={"benchmark_id": "ok"}), 422, "invalid_request"
    )
    assert_error(put("/v1/benchmarks/baselines/x", json={}), 422, "invalid_request")


def test_regression_route_returns_verdicts_method_and_counts():
    client, _ = make(record("base", 100.0), record("slow", 130.0, seed=2))
    client.put("/v1/benchmarks/baselines/main", json={"benchmark_id": "base"})
    reply = client.get(
        "/v1/benchmarks/regression", params={"baseline": "main", "candidate": "slow"}
    )
    assert reply.status_code == 200
    body = reply.json()
    assert body["comparable"] is True and body["reasons"] == [] and body["tolerance_percent"] == 5
    assert body["method"] == "bootstrap difference of medians, percentile interval"
    assert (body["confidence"], body["resamples"]) == (0.95, 2000)
    assert {m["metric"] for m in body["metrics"]} == NAMES
    total = next(m for m in body["metrics"] if m["metric"] == "total_ms")
    assert total["verdict"] == "regression" and total["n_baseline"] == total["n_candidate"] == 20
    assert set(total) >= {
        "direction",
        "median_baseline",
        "median_candidate",
        "difference",
        "difference_percent",
        "interval_low",
        "interval_high",
    }


def test_regression_not_comparable_and_errors():
    client, _ = make(record("base"), record("other", model_id="x/y"))
    client.put("/v1/benchmarks/baselines/main", json={"benchmark_id": "base"})
    body = client.get(
        "/v1/benchmarks/regression", params={"baseline": "main", "candidate": "other"}
    ).json()
    assert (
        body["comparable"] is False and body["metrics"] == [] and "model differs" in body["reasons"]
    )
    get = client.get
    assert_error(
        get("/v1/benchmarks/regression", params={"baseline": "no", "candidate": "other"}),
        404,
        "baseline_not_found",
    )
    assert_error(
        get("/v1/benchmarks/regression", params={"baseline": "main", "candidate": "no"}),
        404,
        "benchmark_not_found",
    )
    for tolerance in (-1, 101):
        params = {"baseline": "main", "candidate": "other", "tolerance_percent": tolerance}
        assert_error(get("/v1/benchmarks/regression", params=params), 422, "invalid_request")
    assert_error(
        get("/v1/benchmarks/regression"), 422, "invalid_request"
    )  # not "benchmark_not_found"


def test_cost_route():
    client, _ = make(record("b1"), record("bad", status="failed"))
    reply = client.get(
        "/v1/benchmarks/cost", params={"benchmark_id": "b1", "hourly_price": 3.6, "currency": "USD"}
    )
    assert reply.status_code == 200
    body = reply.json()
    assert body["estimate"] is True and body["currency"] == "USD" and body["hourly_price"] == 3.6
    assert body["assumptions"] and body["environment"]["engine"] == "fake"
    assert (
        body["cost_per_million_output_tokens"] is not None and body["cost_per_request"] is not None
    )
    assert body["n_observations"] == 20
    get = client.get
    ok = {"hourly_price": 1, "currency": "USD"}
    assert_error(
        get("/v1/benchmarks/cost", params={"benchmark_id": "no", **ok}), 404, "benchmark_not_found"
    )
    assert_error(
        get("/v1/benchmarks/cost", params={"benchmark_id": "bad", **ok}),
        422,
        "benchmark_not_completed",
    )
    for bad in (
        {"hourly_price": 0},
        {"hourly_price": 1_000_001},
        {"currency": "usd"},
        {"currency": "US"},
    ):
        params = {"benchmark_id": "b1", **ok, **bad}
        assert_error(get("/v1/benchmarks/cost", params=params), 422, "invalid_request")
    assert_error(get("/v1/benchmarks/cost", params={"benchmark_id": "b1"}), 422, "invalid_request")


def test_static_paths_are_not_read_as_benchmark_ids():
    client, _ = make(record("b1"))
    assert client.get("/v1/benchmarks/baselines").status_code == 200
    assert_error(client.get("/v1/benchmarks/regression"), 422, "invalid_request")
    assert_error(client.get("/v1/benchmarks/cost"), 422, "invalid_request")
    assert client.get("/v1/benchmarks/b1").status_code == 200


def test_routes_are_in_the_openapi_document():
    client, _ = make()
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {
        "/v1/benchmarks/baselines",
        "/v1/benchmarks/baselines/{name}",
        "/v1/benchmarks/regression",
        "/v1/benchmarks/cost",
    } <= paths


def test_a_prompt_marker_never_reaches_a_response_or_a_log(caplog):
    caplog.set_level(logging.DEBUG)
    container = build_container(
        Settings(_env_file=None),
        FakeModelExecution(),
        benchmark_repository=InMemoryBenchmarkRepository(),
        baseline_repository=InMemoryBaselineRepository(),
    )
    container.load_model.execute()
    client = TestClient(create_app(container), raise_server_exceptions=False)
    body = {"prompt": MARKER, "max_new_tokens": 3, "warmup_runs": 1, "measured_runs": 5}
    with client:
        ids = [client.post("/v1/benchmarks", json=body).json()["benchmark_id"] for _ in range(2)]
        texts = [
            client.put("/v1/benchmarks/baselines/main", json={"benchmark_id": ids[0]}).text,
            client.get("/v1/benchmarks/baselines").text,
            client.get(
                "/v1/benchmarks/regression", params={"baseline": "main", "candidate": ids[1]}
            ).text,
            client.get(
                "/v1/benchmarks/cost",
                params={"benchmark_id": ids[0], "hourly_price": 1, "currency": "EUR"},
            ).text,
        ]
        texts += [
            client.get("/v1/observability/summary").text,
            client.get("/v1/observability/events").text,
        ]
    assert all(t for t in texts)
    assert MARKER not in " ".join(texts) + caplog.text


@pytest.mark.parametrize(
    "path", ["/v1/benchmarks/baselines/a%20b", "/v1/benchmarks/baselines/" + "x" * 65]
)
def test_a_bad_name_in_the_path_is_an_invalid_request(path):
    client, _ = make(record("b1"))
    assert_error(client.put(path, json={"benchmark_id": "b1"}), 422, "invalid_request")
