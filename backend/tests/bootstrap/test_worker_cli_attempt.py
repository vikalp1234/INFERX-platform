"""How the worker treats one attempt, with a scripted API client (no network, no processes)."""

import threading

from app.adapters.outbound.worker.http_client import ApiUnreachableError, RegisterReply
from app.application.dto.benchmark_task import BenchmarkTask
from app.application.services.worker_broker import ClaimedTask
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.bootstrap.worker_cli import _run_attempt
from app.domain.exceptions import ModelLoadError, StaleAttemptError
from app.domain.inference.generation import GenerationConfig
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution

SETTINGS = Settings(_env_file=None, worker_drain_timeout_s=0.3)
SPEC = SETTINGS.to_model_spec()
TASK = BenchmarkTask("hello", GenerationConfig(max_new_tokens=3), 0, 3, None)
CLAIMED = ClaimedTask("a" * 32, TASK)
REPLY = RegisterReply("w" * 32, heartbeat_s=0.05, heartbeat_timeout_s=0.3, claim_wait_s=0.1)


class ScriptedClient:
    def __init__(self, heartbeat=lambda: False):
        self.heartbeat_behaviour = heartbeat
        self.calls = []

    def heartbeat(self, worker_id, attempt_id, done):
        self.calls.append("heartbeat")
        return self.heartbeat_behaviour()

    def result(self, *a):
        self.calls.append("result")

    def error(self, worker_id, attempt_id, code):
        self.calls.append(f"error:{code}")

    def release(self, *a):
        self.calls.append("release")

    def drain(self, *a):
        self.calls.append("drain")

    def reported(self):
        return [c for c in self.calls if c != "heartbeat"]


class WaitsForCancel:
    """A measurer that keeps going until it is told to stop, then returns a partial record."""

    def __init__(self):
        execution = FakeModelExecution()
        execution.load(SPEC)
        self.inner = MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        assert cancel.wait(5), "the worker never asked the measurer to stop"
        return self.inner.run(task, cancel, on_progress)


def attempt(client, measurer, stop=None):
    _run_attempt(client, REPLY, CLAIMED, measurer, SETTINGS, stop or threading.Event())


def raise_stale():
    raise StaleAttemptError("stale")


def raise_unreachable():
    raise ApiUnreachableError("down")


def test_a_stale_heartbeat_makes_the_worker_stop_and_discard_its_result():
    client = ScriptedClient(raise_stale)
    attempt(client, WaitsForCancel())
    assert client.reported() == []


def test_an_api_that_stays_unreachable_past_the_lease_makes_the_worker_discard_the_attempt():
    client = ScriptedClient(raise_unreachable)
    attempt(client, WaitsForCancel())
    assert client.reported() == []


def test_a_cancel_in_the_heartbeat_reply_returns_the_partial_record():
    client = ScriptedClient(lambda: True)
    attempt(client, WaitsForCancel())
    assert client.reported() == ["result"]


def test_a_measurer_error_is_reported_with_a_stable_code_and_no_message():
    class Fails:
        def run(self, *a, **k):
            raise ModelLoadError("secret detail")

    client = ScriptedClient()
    attempt(client, Fails())
    assert client.reported() == ["error:model_load_failed"]


def test_a_stop_signal_drains_then_releases_after_the_drain_time():
    stop = threading.Event()
    stop.set()
    client = ScriptedClient()
    attempt(client, WaitsForCancel(), stop)
    assert client.reported() == ["drain", "release"]
