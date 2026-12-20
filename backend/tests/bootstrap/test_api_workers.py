import json
import logging
import threading
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.adapters.worker_messages import decode_task, encode_record
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_benchmark_jobs import poll, start
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

TOKEN = "fake-test-worker-key-" + "x" * 16
MARKER = "WORKER-ROUTE-MARKER-5d1a"
SPEC = Settings(_env_file=None).to_model_spec()  # the API's pinned model
INTERNAL = "/v1/internal/workers"


def make(token=TOKEN, **settings):
    settings.setdefault("benchmark_execution", "remote")
    settings.setdefault("worker_token", token)
    settings.setdefault("worker_heartbeat_s", 0.1)
    settings.setdefault("worker_heartbeat_timeout_s", 0.6)
    settings.setdefault("worker_claim_wait_s", 0.3)
    repo = InMemoryBenchmarkRepository()
    container = build_container(
        Settings(_env_file=None, **settings),
        FakeModelExecution(),
        benchmark_repository=repo,
    )
    container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), container, repo


class Worker:
    """What a standalone worker does, over the HTTP API."""

    def __init__(self, client, token=TOKEN, name="w1", model=SPEC.model_id, revision=SPEC.revision):
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}
        self.body = {
            "name": name,
            "engine": "fake",
            "engine_version": "1",
            "model_id": model,
            "revision": revision,
        }
        self.worker_id = None
        execution = FakeModelExecution()
        execution.load(SPEC)
        self.measurer = MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)

    def post(self, path, body=None):
        return self.client.post(f"{INTERNAL}{path}", json=body or {}, headers=self.headers)

    def register(self):
        reply = self.post("/register", self.body)
        if reply.status_code == 200:
            self.worker_id = reply.json()["worker_id"]
        return reply

    def claim(self, tries=20):
        for _ in range(tries):
            reply = self.post(f"/{self.worker_id}/claim")
            if reply.status_code == 200:
                return reply.json()
        raise AssertionError("no task offered")

    def record_json(self, message):
        claimed = decode_task(message)
        return encode_record(self.measurer.run(claimed.task))

    def result(self, message, record=None):
        record = record if record is not None else self.record_json(message)
        path = f"/{self.worker_id}/attempts/{message['attempt_id']}/result"
        return self.post(path, record)

    def heartbeat(self, message, done=0):
        path = f"/{self.worker_id}/attempts/{message['attempt_id']}/heartbeat"
        return self.post(path, {"completed_runs": done})


def test_settings_remote_defaults_and_bounds():
    s = Settings(_env_file=None)
    assert s.benchmark_execution == "process" and s.worker_token is None
    assert (s.worker_api_url, s.worker_drain_timeout_s) == ("http://127.0.0.1:8000", 60.0)
    assert s.worker_allow_insecure is False and s.worker_claim_wait_s == 10.0
    assert Settings(_env_file=None, benchmark_execution="remote").benchmark_execution == "remote"
    for bad in ({"worker_drain_timeout_s": 0}, {"worker_claim_wait_s": 0}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **bad)


@pytest.mark.parametrize("token", [None, "short", "x" * 31])
def test_remote_mode_without_a_long_enough_token_stops_with_a_fixed_message(token):
    with pytest.raises(ValueError) as caught:
        build_container(
            Settings(_env_file=None, benchmark_execution="remote", worker_token=token),
            FakeModelExecution(),
        )
    assert "at least 32 characters" in str(caught.value)
    assert token is None or token not in str(caught.value) + repr(caught.value)


def test_internal_routes_do_not_exist_outside_remote_mode():
    container = build_container(Settings(_env_file=None), FakeModelExecution())
    client = TestClient(create_app(container), raise_server_exceptions=False)
    reply = client.post(
        f"{INTERNAL}/register", json={}, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert reply.status_code == 404
    assert client.get("/v1/workers").json() == {"items": []}


def test_missing_or_wrong_token_is_401_and_the_token_is_in_no_response_log_or_openapi(caplog):
    caplog.set_level(logging.DEBUG)
    client, _, _ = make()
    wrong = "wrong-" + "y" * 40
    seen = []
    for headers in ({}, {"Authorization": f"Bearer {wrong}"}, {"Authorization": "Basic abc"}):
        reply = client.post(f"{INTERNAL}/register", json={}, headers=headers)
        seen.append(reply.text)
        assert reply.status_code == 401 and reply.json()["error"]["code"] == "unauthorized_worker"
    seen.append(json.dumps(client.get("/openapi.json").json()))
    seen.append(client.get("/v1/observability/summary").text)
    seen.append(client.get("/v1/observability/events").text)
    blob = " ".join(seen) + caplog.text
    assert TOKEN not in blob and wrong not in blob and INTERNAL not in seen[-3]


def test_register_claim_heartbeat_result_flow_through_the_http_api():
    client, _, repo = make()
    with client:
        worker = Worker(client)
        reply = worker.register()
        assert reply.status_code == 200
        assert set(reply.json()) == {
            "worker_id",
            "heartbeat_s",
            "heartbeat_timeout_s",
            "claim_wait_s",
        }
        job_id = start(client, prompt=f"{MARKER} hi").json()["job_id"]
        message = worker.claim()
        assert message["prompt"] == f"{MARKER} hi" and message["measured_runs"] == 3
        assert worker.heartbeat(message, 1).json() == {"cancel": False}
        assert worker.result(message).status_code == 204
        final = poll(client, job_id, {"completed"})
        assert final["attempts"] == 1
        record = client.get(f"/v1/benchmarks/{final['benchmark_id']}").json()
        assert record["status"] == "completed" and MARKER not in json.dumps(record)
        assert repo.count() == 1


def test_job_start_without_a_worker_is_503_worker_unavailable():
    client, _, _ = make()
    with client:
        reply = start(client)
        assert reply.status_code == 503 and reply.json()["error"]["code"] == "worker_unavailable"
        assert client.get("/v1/benchmarks/jobs").json()["items"] == []


def test_stale_result_is_409_and_the_job_still_has_one_record():
    client, _, repo = make()
    with client:
        worker = Worker(client)
        worker.register()
        job_id = start(client).json()["job_id"]
        first = worker.claim()
        time.sleep(0.9)  # silence: the lease is lost and the job retries
        stale = worker.result(first)
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_attempt"
        second = worker.claim()
        assert second["attempt_id"] != first["attempt_id"]
        assert worker.result(second).status_code == 204
        final = poll(client, job_id, {"completed"})
        assert final["attempts"] == 2 and repo.count() == 1


def test_model_mismatch_on_register_is_409():
    client, _, _ = make()
    with client:
        reply = Worker(client, model="other/model").register()
        assert reply.status_code == 409 and reply.json()["error"]["code"] == "model_mismatch"
        assert Worker(client, revision="b" * 40).register().status_code == 409


def test_unknown_worker_and_attempt_are_404_and_409():
    client, _, _ = make()
    with client:
        worker = Worker(client)
        worker.worker_id = "0" * 32
        assert worker.post(f"/{worker.worker_id}/claim").status_code == 404
        worker.register()
        path = f"/{worker.worker_id}/attempts/{'1' * 32}/heartbeat"
        assert worker.post(path, {"completed_runs": 0}).status_code == 409


def test_a_result_body_is_not_read_or_parsed_before_the_token_is_checked():
    client, _, _ = make()
    path = f"{INTERNAL}/{'a' * 32}/attempts/{'b' * 32}/result"
    reply = client.post(path, content=b"{not json", headers={"content-type": "application/json"})
    assert reply.status_code == 401 and reply.json()["error"]["code"] == "unauthorized_worker"


def test_oversized_and_malformed_result_bodies_are_rejected_and_nothing_is_stored():
    client, _, repo = make()
    with client:
        worker = Worker(client)
        worker.register()
        job_id = start(client).json()["job_id"]
        message = worker.claim()
        good = worker.record_json(message)
        bad = {**good, "model_id": f"other/{MARKER}"}
        reply = worker.result(message, bad)
        assert reply.status_code == 422 and MARKER not in reply.text
        assert reply.json()["error"]["code"] == "invalid_worker_message"
        path = f"{INTERNAL}/{worker.worker_id}/attempts/{message['attempt_id']}/result"
        huge = client.post(path, content=b"x" * (5 * 1024 * 1024), headers=worker.headers)
        assert huge.status_code == 413
        assert repo.count() == 0
        assert worker.result(message, good).status_code == 204  # the attempt is still current
        poll(client, job_id, {"completed"})
        assert repo.count() == 1


def test_a_big_but_valid_result_body_is_accepted_up_to_the_route_cap():
    client, _, _ = make(max_new_tokens=8)
    with client:
        worker = Worker(client)
        worker.register()
        start(client, measured_runs=200, warmup_runs=0)
        message = worker.claim()
        record = worker.record_json(message)
        for observation in record["observations"]:
            observation["output_tokens"] = 8
            observation["token_offsets_ns"] = [1_000_000_000 * i for i in range(1, 9)]
        record["environment"] = {f"key{i}": "v" * 190 for i in range(64)}
        record["limitations"] = ["y" * 480] * 20
        body = json.dumps(record).encode()
        assert len(body) > 65536  # over the default body cap, under the 4 MiB result cap
        path = f"{INTERNAL}/{worker.worker_id}/attempts/{message['attempt_id']}/result"
        headers = {**worker.headers, "content-type": "application/json"}
        assert client.post(path, content=body, headers=headers).status_code == 204


def test_cancel_reaches_the_worker_through_the_heartbeat_reply():
    client, _, _ = make(worker_heartbeat_timeout_s=5.0)
    with client:
        worker = Worker(client)
        worker.register()
        job_id = start(client).json()["job_id"]
        message = worker.claim()
        client.post(f"/v1/benchmarks/jobs/{job_id}/cancel")
        deadline = time.monotonic() + 3
        while not worker.heartbeat(message).json()["cancel"]:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        cancelled = decode_task(message).task
        execution = FakeModelExecution()
        execution.load(SPEC)
        stop = threading.Event()
        stop.set()
        partial = MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC).run(cancelled, stop)
        assert worker.result(message, encode_record(partial)).status_code == 204
        assert poll(client, job_id, {"cancelled"})["status"] == "cancelled"


def test_public_worker_routes_show_health_and_no_prompt_or_token():
    client, _, _ = make()
    with client:
        worker = Worker(client, name="alpha")
        worker.register()
        job_id = start(client, prompt=f"{MARKER} hi").json()["job_id"]
        message = worker.claim()
        listing = client.get("/v1/workers")
        item = listing.json()["items"][0]
        assert set(item) == {
            "worker_id", "name", "state", "engine", "engine_version", "model_id", "revision",
            "started_at", "last_contact_age_s", "current_attempt_id", "jobs_completed",
            "jobs_failed", "last_error_code",
        }  # fmt: skip
        assert item["state"] == "busy" and item["current_attempt_id"] == message["attempt_id"]
        one = client.get(f"/v1/workers/{item['worker_id']}")
        assert one.json() == item or one.json()["worker_id"] == item["worker_id"]
        assert client.get(f"/v1/workers/{'0' * 32}").json()["error"]["code"] == "worker_not_found"
        assert MARKER not in listing.text + one.text and TOKEN not in listing.text + one.text
        worker.result(message)
        poll(client, job_id, {"completed"})
        assert client.get("/v1/workers").json()["items"][0]["jobs_completed"] == 1


def test_release_and_drain_and_deregister_routes():
    client, _, _ = make()
    with client:
        worker = Worker(client)
        worker.register()
        assert worker.post(f"/{worker.worker_id}/drain").status_code == 204
        assert client.get("/v1/workers").json()["items"][0]["state"] == "draining"
        assert worker.post(f"/{worker.worker_id}/deregister").status_code == 204
        assert client.get("/v1/workers").json()["items"] == []


def test_failed_token_checks_are_counted_without_any_header_content():
    client, container, _ = make()
    for headers in ({}, {"Authorization": "Bearer wrong-" + "y" * 40}):
        client.post(f"{INTERNAL}/register", json={}, headers=headers)
    counters = client.get("/v1/observability/summary").json()["counters"]
    series = [c for c in counters if c["name"] == "worker_auth_failures_total"]
    assert series and series[0]["value"] == 2 and series[0].get("labels", {}) == {}
    assert "wrong-" not in client.get("/v1/observability/summary").text
