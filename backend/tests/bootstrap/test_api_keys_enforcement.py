import asyncio
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.adapters.inbound.http.api_key_auth import ApiKeyMiddleware
from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.domain.access.api_key import digest_key, format_key
from app.infrastructure.config.settings import Settings
from app.infrastructure.observability.logging import JsonFormatter
from tests.bootstrap.test_api_workers import INTERNAL, TOKEN, Worker
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_api_key_repository import InMemoryApiKeyRepository

REFUSED = "API key missing or not accepted"


def build(repository=None, load=True, **settings):
    settings.setdefault("api_key_auth", True)
    container = build_container(
        Settings(_env_file=None, **settings),
        FakeModelExecution(),
        api_key_repository=repository,
    )
    if load:
        container.load_model.execute()
    return create_app(container), container


def bearer(presented, scheme="Bearer"):
    return {"Authorization": f"{scheme} {presented}"}


def assert_refused(reply):
    assert reply.status_code == 401
    assert reply.json()["error"]["code"] == "unauthorized"
    assert reply.json()["error"]["message"] == REFUSED
    assert reply.headers["www-authenticate"] == "Bearer"


def test_every_route_needs_a_key():
    app, _ = build()
    with TestClient(app) as client:
        routes = [
            (method, re.sub(r"\{[^}]+\}", "x", path))
            for path, operations in app.openapi()["paths"].items()
            for method in operations
        ]
        assert len(routes) > 30  # the walk really saw the API
        routes += [("get", "/docs"), ("get", "/redoc"), ("get", "/openapi.json")]
        for method, path in routes:
            reply = client.request(method, path)
            if path == "/health":
                assert reply.status_code == 200
            else:
                assert reply.status_code == 401, f"{method} {path}"
                assert_refused(reply)


def test_near_miss_paths_are_closed():
    app, _ = build()
    with TestClient(app) as client:
        for path in ("/health/", "/v1/internal/workers", "/nope"):
            assert_refused(client.get(path, follow_redirects=False))


def test_a_key_opens_the_api():
    app, container = build()
    with TestClient(app) as client:
        _, presented = container.manage_api_keys.create("laptop")
        for scheme in ("Bearer", "bearer"):
            assert client.get("/v1/model", headers=bearer(presented, scheme)).status_code == 200


def test_wrong_revoked_and_expired_keys_read_the_same():
    repository = InMemoryApiKeyRepository()
    app, container = build(repository)
    with TestClient(app) as client:
        revoked, revoked_text = container.manage_api_keys.create("a")
        container.manage_api_keys.revoke(revoked.key_id)
        expired, expired_text = container.manage_api_keys.create("b", expires_days=1)
        repository.rows[expired.key_id] = expired.__class__(
            expired.key_id,
            expired.name,
            expired.digest,
            expired.created_at,
            datetime.now(UTC) - timedelta(seconds=1),
        )
        wrong = format_key(revoked.key_id, secrets.token_urlsafe(32))
        bodies = []
        for presented in (wrong, revoked_text, expired_text):
            reply = client.get("/v1/model", headers=bearer(presented))
            assert_refused(reply)
            body = reply.json()["error"]
            body.pop("request_id")
            bodies.append(body)
        assert bodies[0] == bodies[1] == bodies[2]
        _, good = container.manage_api_keys.create("c")
        summary = client.get("/v1/observability/summary", headers=bearer(good)).json()
    failures = [c for c in summary["counters"] if c["name"] == "api_key_auth_failures_total"]
    assert [c["value"] for c in failures] == [3]


def test_a_rejected_request_body_is_not_read():
    app, _ = build(max_body_bytes=1024)
    with TestClient(app) as client:
        assert_refused(client.post("/v1/tokenize", json={"prompt": "x" * 5000}))


def test_each_key_has_its_own_limit():
    app, container = build(api_key_requests_per_minute=2)
    with TestClient(app) as client:
        _, first = container.manage_api_keys.create("a")
        _, second = container.manage_api_keys.create("b")
        for _ in range(2):
            assert client.get("/v1/model", headers=bearer(first)).status_code == 200
        limited = client.get("/v1/model", headers=bearer(first))
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert int(limited.headers["retry-after"]) >= 1
        assert client.get("/v1/model", headers=bearer(second)).status_code == 200
        for _ in range(5):
            assert client.get("/health").status_code == 200


def test_a_rate_limited_request_is_logged_with_its_key_id(caplog):
    app, container = build(api_key_requests_per_minute=1)
    with TestClient(app) as client:
        key, presented = container.manage_api_keys.create("a")
        client.get("/v1/model", headers=bearer(presented))
        with caplog.at_level(logging.INFO):
            caplog.clear()
            assert client.get("/v1/model", headers=bearer(presented)).status_code == 429
    formatter = JsonFormatter()
    logged = "\n".join(formatter.format(r) for r in caplog.records)
    assert f'"api_key_id": "{key.key_id}"' in logged
    assert presented not in logged


def test_a_database_outage_never_lets_a_request_in():
    app, _ = build(InMemoryApiKeyRepository(fail=True))
    with TestClient(app) as client:
        reply = client.get("/v1/model", headers=bearer(format_key("0a1b2c3d", "x" * 43)))
    assert reply.status_code == 503
    assert reply.json()["error"]["code"] == "persistence_unavailable"


def test_logs_hold_the_id_but_never_the_key(caplog):
    app, container = build()
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        key, presented = container.manage_api_keys.create("a")
        accepted = client.get("/v1/model", headers=bearer(presented))
        rejected = client.get("/v1/model", headers=bearer(presented + "x"))
    formatter = JsonFormatter()
    logged = "\n".join(formatter.format(r) for r in caplog.records)
    assert f'"api_key_id": "{key.key_id}"' in logged
    everything = logged + accepted.text + rejected.text
    for hidden in (presented, presented.split("_", 2)[2], digest_key(presented)):
        assert hidden not in everything


def test_streaming_works_with_a_key():
    app, container = build()
    with TestClient(app) as client:
        _, presented = container.manage_api_keys.create("a")
        reply = client.post(
            "/v1/generate/stream", json={"prompt": "hello"}, headers=bearer(presented)
        )
    assert reply.status_code == 200
    assert "event: token" in reply.text and "event: done" in reply.text


def test_the_worker_routes_keep_their_own_token():
    app, container = build(benchmark_execution="remote", worker_token=TOKEN)
    with TestClient(app) as client:
        _, presented = container.manage_api_keys.create("a")
        assert Worker(client).register().status_code == 200
        reply = client.post(f"{INTERNAL}/register", json={}, headers=bearer(presented))
    assert reply.status_code == 401
    assert reply.json()["error"]["code"] == "unauthorized_worker"


def _startup_messages(caplog, app):
    with caplog.at_level(logging.WARNING), TestClient(app):
        pass
    return [r.getMessage() for r in caplog.records]


def test_production_without_auth_warns(caplog):
    app, _ = build(load=False, api_key_auth=False, env="production")
    assert "api_key_auth_disabled" in _startup_messages(caplog, app)


def test_auth_without_a_key_warns(caplog):
    app, _ = build(load=False)
    assert "api_key_auth_without_keys" in _startup_messages(caplog, app)


def test_an_outage_at_startup_only_logs(caplog):
    app, _ = build(InMemoryApiKeyRepository(fail=True), load=False)
    assert "api_key_check_failed" in _startup_messages(caplog, app)


def test_off_by_default():
    app, _ = build(api_key_auth=False)
    with TestClient(app) as client:
        assert client.get("/v1/model").status_code == 200
    assert Settings(_env_file=None).api_key_auth is False


def test_a_websocket_is_refused_without_reaching_the_app():
    sent = []

    async def app(scope, receive, send):
        raise AssertionError("reached the app")

    async def send(message):
        sent.append(message)

    middleware = ApiKeyMiddleware(app, authenticate=None, limiter=None, metrics=None)
    asyncio.run(middleware({"type": "websocket", "path": "/v1/x"}, None, send))
    assert sent == [{"type": "websocket.close", "code": 1008}]
