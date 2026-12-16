import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository
from tests.fakes.in_memory_run_repository import InMemoryRunRepository


def make_client(fake=None, loaded=True, **settings):
    fake = fake or FakeModelExecution()
    settings.setdefault("max_new_tokens", 8)
    container = build_container(
        Settings(_env_file=None, **settings),
        fake,
        run_repository=InMemoryRunRepository(),
        benchmark_repository=InMemoryBenchmarkRepository(),
        experiment_repository=InMemoryExperimentRepository(),
        evaluation_repository=InMemoryEvaluationRepository(),
    )
    if loaded:
        container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), fake, container


def summary(client):
    r = client.get("/v1/observability/summary")
    assert r.status_code == 200
    return r.json()


def counter(body, name, **labels):
    return sum(c["value"] for c in body["counters"] if c["name"] == name and c["labels"] == labels)


def test_summary_shape_and_zero_state_on_fresh_server():
    client, _, _ = make_client()
    body = summary(client)
    assert set(body) == {
        "started_at", "uptime_s", "counters", "gauges", "histograms", "internal_errors",
    }  # fmt: skip
    assert body["uptime_s"] >= 0 and body["internal_errors"] == 0
    assert all(
        h["p50"]["value"] is None and h["p50"]["reason"] == "insufficient_samples"
        for h in body["histograms"]
    )
    # a request is counted when it finishes, so this first summary call is not in its own answer
    route = "/v1/observability/summary"
    assert counter(body, "http_requests_total", route=route, method="GET", status_class="2xx") == 0


def test_summary_reflects_real_requests():
    client, _, _ = make_client()
    for _ in range(3):
        client.get("/health")
    client.get("/v1/runs/does-not-exist")
    client.post("/v1/generate", json={"prompt": "hello", "max_new_tokens": 3})
    body = summary(client)
    ok = {"route": "/health", "method": "GET", "status_class": "2xx"}
    assert counter(body, "http_requests_total", **ok) == 3
    missing = {"route": "/v1/runs/{request_id}", "method": "GET", "status_class": "4xx"}
    assert counter(body, "http_requests_total", **missing) == 1
    done = {"kind": "generate", "outcome": "completed", "error_code": "none"}
    assert counter(body, "inference_total", **done) == 1
    ttft = next(h for h in body["histograms"] if h["name"] == "ttft_ms")
    assert ttft["labels"] == {"kind": "generate"} and ttft["count"] == 1
    assert ttft["p50"] == {
        "value": None, "n": 1, "required_n": 5, "reason": "insufficient_samples",
    }  # fmt: skip
    assert ttft["method"] == "histogram_bucket_upper_bound"
    assert set(ttft["buckets"][0]) == {"le", "count"}


def test_events_newest_first_limit_and_dropped():
    client, _, _ = make_client(event_buffer_size=10)
    for i in range(14):
        client.get(f"/v1/runs/r{i}")
    page = client.get("/v1/observability/events?limit=3").json()
    assert set(page) == {"items", "dropped", "capacity"}
    assert len(page["items"]) == 3 and page["capacity"] == 10 and page["dropped"] == 4
    assert set(page["items"][0]) == {
        "time", "request_id", "route", "method", "status", "error_code", "duration_ms",
    }  # fmt: skip
    assert page["items"][0]["route"] == "/v1/runs/{request_id}"
    assert page["items"][0]["error_code"] == "run_not_found"
    assert page["items"][0]["time"] >= page["items"][1]["time"]
    assert len(client.get("/v1/observability/events").json()["items"]) == 10


@pytest.mark.parametrize("limit", ["0", "201", "x", "-1"])
def test_events_limit_bounds(limit):
    client, _, _ = make_client()
    assert_error(client.get(f"/v1/observability/events?limit={limit}"), 422, "invalid_request")


def test_routes_are_read_only():
    client, _, _ = make_client()
    for path in ("/v1/observability/summary", "/v1/observability/events"):
        assert client.post(path, json={}).status_code == 405
        assert client.delete(path).status_code == 405
