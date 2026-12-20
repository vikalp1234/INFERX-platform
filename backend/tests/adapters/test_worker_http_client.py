import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.adapters.outbound.worker.http_client import (
    ApiUnreachableError,
    UnauthorizedError,
    WorkerApiClient,
)
from app.application.dto.worker_view import WorkerInfo
from app.domain.exceptions import (
    InvalidWorkerMessageError,
    ModelMismatchError,
    StaleAttemptError,
    WorkerNotFoundError,
)

TOKEN = "fake-test-worker-key-" + "x" * 16
INFO = WorkerInfo("w1", "fake", "1", "m/id", "r" * 40)


class Script:
    """A tiny HTTP server that answers every POST with a scripted status and JSON body."""

    def __init__(self):
        self.status = 200
        self.body = {}
        self.seen = []
        self.location = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("content-length", 0))
                outer.seen.append(
                    (self.path, self.headers.get("authorization"), self.rfile.read(length))
                )
                payload = json.dumps(outer.body).encode()
                self.send_response(outer.status)
                self.send_header("content-type", "application/json")
                if outer.location:
                    self.send_header("location", outer.location)
                self.send_header("content-length", str(len(payload) if outer.status != 204 else 0))
                self.end_headers()
                if outer.status != 204:
                    self.wfile.write(payload)

            do_GET = do_POST  # noqa: N815 - a redirected POST is followed as a GET

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def script():
    s = Script()
    yield s
    s.close()


def envelope(code):
    return {"error": {"code": code, "message": "fixed", "request_id": "r"}}


def test_register_sends_the_bearer_token_and_returns_the_reply(script):
    script.body = {
        "worker_id": "w" * 32,
        "heartbeat_s": 2.0,
        "heartbeat_timeout_s": 30.0,
        "claim_wait_s": 10.0,
    }
    reply = WorkerApiClient(script.url, TOKEN).register(INFO)
    assert reply.worker_id == "w" * 32 and reply.heartbeat_s == 2.0
    path, auth, body = script.seen[0]
    assert path == "/v1/internal/workers/register" and auth == f"Bearer {TOKEN}"
    assert json.loads(body)["model_id"] == "m/id"


def test_claim_maps_204_to_none_and_200_to_a_task(script):
    client = WorkerApiClient(script.url, TOKEN)
    script.status = 204
    assert client.claim("w" * 32) is None
    script.status = 200
    script.body = {
        "attempt_id": "a" * 32,
        "prompt": "hello",
        "config": {"max_new_tokens": 3},
        "warmup_runs": 0,
        "measured_runs": 1,
        "label": None,
        "request_id": None,
        "tag": None,
    }
    claimed = client.claim("w" * 32)
    assert claimed.attempt_id == "a" * 32 and claimed.task.prompt == "hello"


@pytest.mark.parametrize(
    "status,code,expected",
    [
        (401, "unauthorized_worker", UnauthorizedError),
        (404, "worker_not_found", WorkerNotFoundError),
        (409, "stale_attempt", StaleAttemptError),
        (409, "model_mismatch", ModelMismatchError),
        (422, "invalid_worker_message", InvalidWorkerMessageError),
        (500, "internal_error", ApiUnreachableError),
        (503, "persistence_unavailable", ApiUnreachableError),
    ],
)
def test_status_codes_map_to_the_error_types(script, status, code, expected):
    script.status, script.body = status, envelope(code)
    with pytest.raises(expected):
        WorkerApiClient(script.url, TOKEN).heartbeat("w" * 32, "a" * 32, 1)


def test_errors_never_contain_the_token_or_the_url(script):
    script.status, script.body = 401, envelope("unauthorized_worker")
    with pytest.raises(UnauthorizedError) as unauthorized:
        WorkerApiClient(script.url, TOKEN).register(INFO)
    dead = WorkerApiClient("http://127.0.0.1:1", TOKEN, timeout_s=1.0)
    with pytest.raises(ApiUnreachableError) as unreachable:
        dead.register(INFO)
    for caught in (unauthorized, unreachable):
        text = str(caught.value) + repr(caught.value)
        assert (
            TOKEN not in text
            and "127.0.0.1" not in text
            and str(script.server.server_port) not in text
        )


def test_only_http_and_https_urls_are_accepted():
    for bad in ("file:///etc/passwd", "ftp://host/", "not a url", ""):
        with pytest.raises(ValueError):
            WorkerApiClient(bad, TOKEN)


def test_a_redirect_is_never_followed_so_the_token_goes_to_one_host_only():
    elsewhere, first = Script(), Script()
    try:
        first.status, first.location = 302, elsewhere.url + "/stolen"
        client = WorkerApiClient(first.url, TOKEN)
        with pytest.raises(ApiUnreachableError):
            client.register(INFO)
        assert len(first.seen) == 1 and elsewhere.seen == []
    finally:
        first.close()
        elsewhere.close()
