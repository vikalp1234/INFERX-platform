import threading

from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.fake_resource_probe import FakeResourceProbe, make_reading


def make_client(probe=None):
    container = build_container(
        Settings(_env_file=None),
        FakeModelExecution(),
        resource_probe=probe,
    )
    return TestClient(create_app(container), raise_server_exceptions=False)


def test_snapshot_has_the_documented_shape_and_request_id():
    probe = FakeResourceProbe([make_reading(), make_reading(rss_mb=300, cpu=12.34, sys_cpu=5.0)])
    with make_client(probe) as client:
        r = client.get("/v1/system/resources")
    assert r.status_code == 200 and r.headers["X-Request-ID"]
    body = r.json()
    assert set(body) == {"taken_at", "process", "system", "gpu", "provenance", "note"}
    assert body["taken_at"].endswith("Z")
    assert body["process"] == {"cpu_percent": 12.3, "rss_mb": 300.0, "threads": 4}
    assert body["system"] == {
        "cpu_count": 8,
        "cpu_percent": 5.0,
        "ram_total_mb": 16000.0,
        "ram_available_mb": 800.0,
    }
    assert body["gpu"] == "not captured" and body["provenance"] == "measured"
    assert "0.1 s" in body["note"]


def test_probe_failure_is_a_503_envelope_without_the_exception_text():
    with make_client(FakeResourceProbe(raise_always=True)) as client:
        r = client.get("/v1/system/resources")
    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "resources_unavailable" and err["request_id"]
    assert "secret-probe-detail" not in r.text


def test_concurrent_calls_all_succeed_and_never_overlap_inside_the_probe():
    probe = FakeResourceProbe()
    results: list[int] = []
    with make_client(probe) as client:

        def call():
            results.append(client.get("/v1/system/resources").status_code)

        threads = [threading.Thread(target=call) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert results == [200] * 4
    assert probe.overlap_detected is False
    assert probe.calls == 8


def test_real_probe_endpoint_returns_sane_numbers():
    with make_client() as client:
        body = client.get("/v1/system/resources").json()
    assert body["process"]["rss_mb"] > 0 and body["system"]["cpu_count"] >= 1
    assert 0 <= body["system"]["cpu_percent"] <= 100
