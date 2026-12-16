import asyncio
import io
import json
import logging
import time

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.adapters.inbound.http.access_log import AccessLogMiddleware
from app.adapters.inbound.http.body_limit import BodyLimitMiddleware
from app.adapters.inbound.http.errors import register_error_handlers
from app.adapters.inbound.http.request_id import RequestIdMiddleware
from app.domain.exceptions import InvalidPromptError
from app.infrastructure.observability.logging import configure_logging
from app.infrastructure.observability.metrics import InMemoryMetrics

MARKER = "LEAK-MARKER-9c1e"


def make(max_body=2048):
    metrics = InMemoryMetrics(200)
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=max_body)
    app.add_middleware(AccessLogMiddleware, metrics=metrics)
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)

    @app.get("/ok")
    def ok() -> dict:
        return {"ok": True}

    @app.get("/items/{item_id}")
    def item(item_id: str) -> dict:
        return {"id": item_id}

    @app.get("/invalid")
    def invalid() -> dict:
        raise InvalidPromptError("prompt must not be empty")

    @app.get("/missing")
    def missing() -> dict:
        raise HTTPException(404, "nope")

    @app.get("/boom")
    def boom() -> dict:
        raise RuntimeError(f"boom {MARKER}")

    @app.post("/echo")
    async def echo(request: Request) -> dict:
        return {"n": len(await request.body())}

    @app.get("/slow-stream")
    async def slow_stream() -> StreamingResponse:
        async def gen():
            yield b"a"
            await asyncio.sleep(0.08)
            yield b"b"

        return StreamingResponse(gen(), media_type="text/plain")

    @app.get("/instream-error")
    async def instream_error(request: Request) -> StreamingResponse:
        async def gen():
            yield b"a"
            request.state.error_code = "inference_failed"
            yield b"event: error"

        return StreamingResponse(gen(), media_type="text/plain")

    return TestClient(app, raise_server_exceptions=False), metrics


def series(metrics, name):
    s = metrics.summary()
    return [x for x in (*s.counters, *s.histograms) if x.name == name]


def requests_by_route(metrics):
    return {
        (dict(c.labels)["route"], dict(c.labels)["status_class"]): c.value
        for c in series(metrics, "http_requests_total")
    }


def test_records_route_template_not_raw_path():
    client, m = make()
    client.get("/items/abc123")
    assert requests_by_route(m) == {("/items/{item_id}", "2xx"): 1}


def test_unknown_path_is_unmatched_and_405_is_recorded():
    client, m = make()
    client.get(f"/nope/{MARKER}?q={MARKER}")
    client.post("/ok")
    got = requests_by_route(m)
    assert got[("unmatched", "4xx")] == 1
    assert got[("/ok", "4xx")] == 1 and MARKER not in repr(m.summary())
    assert [e.status for e in reversed(m.events(10).items)] == [404, 405]


def test_422_and_404_and_500_create_failure_events_with_error_code():
    client, m = make()
    client.get("/invalid")
    client.get("/missing")
    client.get("/boom")
    events = {e.route: e for e in m.events(10).items}
    assert (events["/invalid"].status, events["/invalid"].error_code) == (422, "invalid_request")
    assert (events["/missing"].status, events["/missing"].error_code) == (404, "not_found")
    assert (events["/boom"].status, events["/boom"].error_code) == (500, "internal_error")
    assert all(e.request_id for e in events.values())
    assert MARKER not in repr(m.events(10))


def test_413_from_body_limit_is_recorded():
    client, m = make(max_body=10)
    r = client.post("/echo", content=b"x" * 100)
    assert r.status_code == 413
    [event] = m.events(10).items
    assert (event.status, event.error_code) == (413, "payload_too_large")


def test_success_creates_no_failure_event():
    client, m = make()
    client.get("/ok")
    assert m.events(10).items == ()


def test_streaming_request_is_timed_to_the_end_of_the_body():
    client, m = make()
    client.get("/slow-stream")
    [h] = series(m, "http_request_duration_ms")
    assert h.summary.sum >= 70  # the 80 ms gap after the first chunk is included


def test_in_stream_error_is_one_failure_event_with_its_code():
    client, m = make()
    client.get("/instream-error")
    [event] = m.events(10).items
    assert (event.status, event.error_code) == (200, "inference_failed")
    assert requests_by_route(m) == {("/instream-error", "2xx"): 1}  # no second count


def test_client_disconnect_counts_as_aborted():
    m = InMemoryMetrics(10)
    sent = []

    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"a", "more_body": True})
        while (await receive())["type"] != "http.disconnect":
            pass

    messages = iter(
        [{"type": "http.request", "body": b"", "more_body": False}, {"type": "http.disconnect"}]
    )

    async def receive():
        return next(messages)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": "/s", "headers": [], "state": {}}
    asyncio.run(AccessLogMiddleware(inner, metrics=m)(scope, receive, send))
    assert requests_by_route(m) == {("unmatched", "aborted"): 1}
    assert m.events(10).items == ()


def test_access_log_line_has_only_allowed_fields_and_the_request_id():
    stream = io.StringIO()
    configure_logging("INFO", stream)
    try:
        client, _ = make()
        client.get(f"/items/x?q={MARKER}", headers={"X-Request-ID": "req-1"})
        client.get("/boom")
    finally:
        for h in list(logging.getLogger().handlers):
            if getattr(h, "_inferx", False):
                logging.getLogger().removeHandler(h)
    lines = [json.loads(x) for x in stream.getvalue().splitlines()]
    access = [x for x in lines if x["message"] == "http_request"]
    assert set(access[0]) == {
        "timestamp", "level", "logger", "message", "request_id", "route", "method", "status",
        "duration_ms",
    }  # fmt: skip
    assert access[0]["request_id"] == "req-1" and access[0]["route"] == "/items/{item_id}"
    assert access[0]["status"] == 200 and access[0]["level"] == "INFO"
    assert access[1]["level"] == "WARNING" and access[1]["status"] == 500
    assert not any(MARKER in x for x in stream.getvalue().splitlines() if '"app.' in x)


@pytest.mark.parametrize("n", [500])
def test_unknown_paths_do_not_grow_the_series(n):
    client, m = make()
    for i in range(n):
        client.get(f"/nope/{i}")
    assert set(requests_by_route(m)) == {("unmatched", "4xx")}
    assert m.events(500).capacity == 200 and len(m.events(500).items) == 200
    assert time.monotonic() > 0
