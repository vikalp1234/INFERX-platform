import threading

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution

MARKER = "PROMPT-MARKER-xyz"


def make_client(fake=None, loaded=True, **settings):
    fake = fake or FakeModelExecution()
    container = build_container(Settings(_env_file=None, **settings), fake)
    if loaded:
        container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), fake, container


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


def test_model_status_loaded_and_unloaded():
    client, _, container = make_client(loaded=False)
    body = client.get("/v1/model").json()
    assert body["loaded"] is False
    assert body["model_id"] == container.settings.model_id
    container.load_model.execute()
    assert client.get("/v1/model").json()["loaded"] is True


def test_tokenize_returns_counts_and_ids():
    client, _, _ = make_client()
    response = client.post("/v1/tokenize", json={"prompt": "hello brave new world"})
    body = response.json()
    assert response.status_code == 200
    assert body["token_count"] == 4
    assert len(body["token_ids"]) == 4
    assert body["request_id"] == response.headers["x-request-id"]


def test_tokenize_returns_pieces_aligned_with_ids():
    client, _, _ = make_client()
    body = client.post("/v1/tokenize", json={"prompt": "hello brave new world"}).json()
    assert [t["id"] for t in body["tokens"]] == body["token_ids"]
    assert [t["text"] for t in body["tokens"]] == ["hello", "brave", "new", "world"]
    assert len(body["tokens"]) == body["token_count"] > 0


def test_generate_happy_path_returns_labelled_metrics():
    client, _, _ = make_client()
    response = client.post("/v1/generate", json={"prompt": "hello", "max_new_tokens": 3})
    body = response.json()
    assert response.status_code == 200
    assert body["text"] == "fake output text"
    assert body["finish_reason"] == "length"
    assert body["output_tokens"] == 3
    assert body["metrics"]["ttft_ms"]["provenance"] == "measured"
    assert body["metrics"]["kv_cache_bytes_estimate"]["provenance"] == "derived_from_model_config"
    assert body["request_id"] == response.headers["x-request-id"]


def test_sampling_fields_reach_the_port():
    client, fake, _ = make_client()
    client.post(
        "/v1/generate",
        json={"prompt": "hi", "temperature": 0.8, "top_k": 5, "top_p": 0.9, "seed": 3},
    )
    cfg = fake.configs[-1]
    assert (cfg.temperature, cfg.top_k, cfg.top_p, cfg.seed) == (0.8, 5, 0.9, 3)


@pytest.mark.parametrize("path", ["/v1/tokenize", "/v1/generate"])
def test_unloaded_model_is_409_on_post_routes(path):
    client, _, _ = make_client(loaded=False)
    assert_error(client.post(path, json={"prompt": "hi"}), 409, "model_not_loaded")
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"prompt": "hi", "max_new_tokens": 9999},
        {"prompt": "   "},
        {"prompt": ""},
        {"prompt": "x" * 5000},
    ],
)
def test_limits_and_empty_prompt_are_422(payload):
    client, _, _ = make_client()
    response = client.post("/v1/generate", json=payload)
    assert_error(response, 422, "invalid_request")
    assert "x" * 50 not in response.text


def test_inference_failure_is_500_without_prompt_text():
    client, _, _ = make_client(FakeModelExecution(fail_generate=True))
    response = client.post("/v1/generate", json={"prompt": MARKER})
    assert_error(response, 500, "inference_failed")
    assert MARKER not in response.text


class BlockingFake(FakeModelExecution):
    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def generate(self, prompt, config):
        self.entered.set()
        self.release.wait(5)
        return super().generate(prompt, config)


def test_overload_returns_429_with_retry_after_when_busy_and_no_waiting_room():
    fake = BlockingFake()
    client, _, _ = make_client(fake, max_concurrent_requests=1, max_waiting_requests=0)
    first = threading.Thread(
        target=lambda: client.post("/v1/generate", json={"prompt": "a"}), daemon=True
    )
    first.start()
    assert fake.entered.wait(2)
    response = client.post("/v1/generate", json={"prompt": "b"})
    assert_error(response, 429, "overloaded")
    assert response.headers["retry-after"] == "1"
    fake.release.set()
    first.join(5)
    assert client.post("/v1/generate", json={"prompt": "c"}).status_code == 200


def test_autoload_enabled_loads_model_at_startup():
    container = build_container(Settings(_env_file=None, autoload_model=True), FakeModelExecution())
    with TestClient(create_app(container)) as client:
        assert client.get("/v1/model").json()["loaded"] is True


def test_autoload_disabled_does_not_load():
    container = build_container(Settings(_env_file=None), FakeModelExecution())
    with TestClient(create_app(container)) as client:
        assert client.get("/v1/model").json()["loaded"] is False


def test_autoload_failure_keeps_serving_health_and_409():
    container = build_container(
        Settings(_env_file=None, autoload_model=True), FakeModelExecution(fail_load=True)
    )
    with TestClient(create_app(container), raise_server_exceptions=False) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert_error(client.post("/v1/generate", json={"prompt": "hi"}), 409, "model_not_loaded")


# ---- lifecycle controls (v1.0.0 Plan A, Task 2) ----


def post(client, path):
    return client.post(path)


def test_model_status_includes_state():
    client, _, container = make_client(loaded=False)
    assert client.get("/v1/model").json()["state"] == "unloaded"
    container.load_model.execute()
    body = client.get("/v1/model").json()
    assert (body["state"], body["loaded"]) == ("ready", True)


def test_model_control_is_disabled_by_default():
    client, _, _ = make_client(loaded=False)
    for path in ("/v1/model/load", "/v1/model/unload"):
        response = post(client, path)
        assert_error(response, 403, "control_disabled")
        assert "INFERX_" not in response.text
    assert client.get("/v1/model").json()["state"] == "unloaded"


def test_model_control_enabled_load_unload_roundtrip():
    client, _, _ = make_client(loaded=False, model_control_enabled=True)
    assert post(client, "/v1/model/load").json()["state"] == "ready"
    assert post(client, "/v1/model/load").json()["state"] == "ready"  # idempotent
    assert post(client, "/v1/model/unload").json()["state"] == "unloaded"
    assert post(client, "/v1/model/unload").json()["state"] == "unloaded"  # idempotent
    assert_error(client.post("/v1/generate", json={"prompt": "hi"}), 409, "model_not_loaded")


def test_failed_load_reports_error_state_and_retry_succeeds():
    fake = FakeModelExecution(fail_load=True)
    client, _, _ = make_client(fake, loaded=False, model_control_enabled=True)
    assert_error(post(client, "/v1/model/load"), 500, "model_load_failed")
    assert client.get("/v1/model").json()["state"] == "error"
    assert client.get("/health").status_code == 200
    fake.fail_load = False
    assert post(client, "/v1/model/load").json()["state"] == "ready"


def test_unload_during_generate_is_409_busy_and_generate_completes():
    fake = BlockingFake()
    client, _, _ = make_client(fake, model_control_enabled=True, max_waiting_requests=1)
    results = []
    thread = threading.Thread(
        target=lambda: results.append(client.post("/v1/generate", json={"prompt": "a"})),
        daemon=True,
    )
    thread.start()
    assert fake.entered.wait(2)
    assert client.get("/v1/model").json()["state"] == "busy"
    assert_error(post(client, "/v1/model/unload"), 409, "model_busy")
    assert_error(post(client, "/v1/model/load"), 409, "model_busy")
    fake.release.set()
    thread.join(5)
    assert results[0].status_code == 200
    assert client.get("/v1/model").json()["state"] == "ready"


def test_load_while_loading_is_409_loading():
    gate = threading.Event()
    fake = FakeModelExecution(load_gate=gate)
    client, _, _ = make_client(fake, loaded=False, model_control_enabled=True)
    thread = threading.Thread(target=lambda: post(client, "/v1/model/load"), daemon=True)
    thread.start()
    assert fake.load_entered.wait(2)
    assert client.get("/v1/model").json()["state"] == "loading"
    assert_error(post(client, "/v1/model/load"), 409, "model_loading")
    assert_error(client.post("/v1/generate", json={"prompt": "hi"}), 409, "model_loading")
    gate.set()
    thread.join(5)
    assert client.get("/v1/model").json()["state"] == "ready"


def test_model_status_exposes_control_enabled_on_get_load_and_unload():
    client, _, _ = make_client(loaded=False)
    with client:
        assert client.get("/v1/model").json()["control_enabled"] is False
    client, _, _ = make_client(loaded=False, model_control_enabled=True)
    with client:
        assert client.get("/v1/model").json()["control_enabled"] is True
        assert client.post("/v1/model/load").json()["control_enabled"] is True
        assert client.post("/v1/model/unload").json()["control_enabled"] is True


def test_interactive_docs_are_disabled_in_production():
    dev, _, _ = make_client()
    prod, _, _ = make_client(env="production")
    assert dev.get("/docs").status_code == 200
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404


def test_hung_load_is_504_and_state_error_then_retry_works():
    gate = threading.Event()
    fake = FakeModelExecution(load_gate=gate)
    client, _, _ = make_client(
        fake, loaded=False, model_control_enabled=True, model_load_timeout_s=0.2
    )
    response = post(client, "/v1/model/load")
    assert_error(response, 504, "model_load_timeout")
    assert client.get("/v1/model").json()["state"] == "error"
    gate.set()
    assert post(client, "/v1/model/load").status_code == 200
    assert client.get("/v1/model").json()["state"] == "ready"
