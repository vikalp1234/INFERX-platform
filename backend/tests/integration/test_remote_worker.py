"""The standalone worker against a real API: threads, real processes, kills and restarts."""

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from app.adapters.outbound.worker.http_client import WorkerApiClient
from app.application.dto.worker_view import WorkerInfo
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.bootstrap.worker_cli import main as worker_main
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.integration.test_stream_disconnect import running_server, wait_for

TOKEN = "fake-test-worker-key-" + "x" * 16
MARKER = "REMOTE-WORKER-MARKER-3e8b"
SHORT = "too-short-" + "k" * 3
INSECURE = "http://example.invalid:8000"
BACKEND = Path(__file__).resolve().parents[2]
API_SETTINGS = dict(
    benchmark_execution="remote",
    worker_token=TOKEN,
    worker_heartbeat_s=0.1,
    worker_heartbeat_timeout_s=2.0,
    worker_claim_wait_s=0.3,
    shutdown_grace_s=1.0,
)


def body(**over):
    return {
        "prompt": f"{MARKER} hi",
        "max_new_tokens": 3,
        "warmup_runs": 1,
        "measured_runs": 3,
    } | over


def workers(url):
    return httpx.get(f"{url}/v1/workers", timeout=5).json()["items"]


def job(url, job_id):
    return httpx.get(f"{url}/v1/benchmarks/jobs/{job_id}", timeout=5).json()


def start_job(url, **over):
    reply = httpx.post(f"{url}/v1/benchmarks/jobs", json=body(**over), timeout=5)
    assert reply.status_code == 202, reply.text
    return reply.json()["job_id"]


def wait_job(url, job_id, statuses, timeout=30.0):
    assert wait_for(lambda: job(url, job_id)["status"] in statuses, timeout), job(url, job_id)
    return job(url, job_id)


def idle_worker(url):
    return wait_for(lambda: any(w["state"] == "idle" for w in workers(url)), 20)


@contextmanager
def worker_thread(url, delay=0.0, name="t1", drain=20.0):
    settings = Settings(
        _env_file=None,
        worker_api_url=url,
        worker_token=TOKEN,
        worker_name=name,
        worker_drain_timeout_s=drain,
    )

    def factory():
        execution = FakeModelExecution(generate_delay_s=delay)
        execution.load(settings.to_model_spec())
        spec = settings.to_model_spec()
        return MeasureBenchmark(execution, FakeEnvironmentProbe(), spec), "fake", "1"

    stop, result = threading.Event(), []
    thread = threading.Thread(
        target=lambda: result.append(
            worker_main(settings=settings, measurer_factory=factory, stop=stop)
        ),
        daemon=True,
    )
    thread.start()
    try:
        yield stop, result
    finally:
        stop.set()
        thread.join(15)


def worker_process(url, delay=0.0, drain=20.0, name="p1"):
    env = {
        **os.environ,
        "INFERX_WORKER_API_URL": url,
        "INFERX_WORKER_TOKEN": TOKEN,
        "INFERX_WORKER_NAME": name,
        "INFERX_WORKER_DRAIN_TIMEOUT_S": str(drain),
        "INFERX_LOG_LEVEL": "INFO",
        "FAKE_GENERATE_DELAY_S": str(delay),
    }
    return subprocess.Popen(  # noqa: S603 - fixed test command
        [sys.executable, "-m", "tests.fakes.remote_worker_entry"],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def api_process(port, db):
    env = {**os.environ, "INFERX_WORKER_TOKEN": TOKEN}
    proc = subprocess.Popen(  # noqa: S603 - fixed test command
        [
            sys.executable,
            "-m",
            "tests.fakes.remote_api_entry",
            "--port",
            str(port),
            "--db",
            str(db),
        ],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert proc.stdout.readline().strip() == "READY"
    return proc


@pytest.fixture
def reaper():
    started = []
    yield started
    for proc in started:
        if proc.poll() is None:
            proc.kill()
        proc.wait(10)
        for stream in (proc.stdout, proc.stderr):
            if stream:
                stream.close()


def test_a_job_runs_on_the_standalone_worker_and_the_record_is_stored_once():
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        with worker_thread(url):
            assert idle_worker(url)
            done = wait_job(url, start_job(url), {"completed"})
            assert done["attempts"] == 1 and done["completed_runs"] == 3
            record = httpx.get(f"{url}/v1/benchmarks/{done['benchmark_id']}").json()
            assert record["status"] == "completed" and len(record["observations"]) == 3
            assert httpx.get(f"{url}/v1/benchmarks").json()["total"] == 1
            assert workers(url)[0]["jobs_completed"] == 1 and workers(url)[0]["state"] == "idle"


def test_cancel_reaches_the_worker_and_the_partial_record_is_cancelled():
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        with worker_thread(url, delay=0.1):
            assert idle_worker(url)
            job_id = start_job(url, measured_runs=40, warmup_runs=0)
            assert wait_for(lambda: workers(url)[0]["state"] == "busy", 10)
            time.sleep(0.5)
            httpx.post(f"{url}/v1/benchmarks/jobs/{job_id}/cancel")
            done = wait_job(url, job_id, {"cancelled"})
            record = httpx.get(f"{url}/v1/benchmarks/{done['benchmark_id']}").json()
            assert record["status"] == "cancelled" and 0 < len(record["observations"]) < 40


def test_silent_worker_is_marked_lost_and_the_job_fails_after_the_attempts():
    settings = API_SETTINGS | {"worker_heartbeat_timeout_s": 1.0}
    with running_server(FakeModelExecution(), **settings) as (url, container):
        client = WorkerApiClient(url, TOKEN)
        spec = Settings(_env_file=None).to_model_spec()
        info = WorkerInfo("silent", "fake", "1", spec.model_id, spec.revision)
        worker_id = client.register(info).worker_id
        job_id = start_job(url)
        assert client.claim(worker_id, 0.3) or client.claim(worker_id, 0.3)
        time.sleep(1.6)  # no heartbeat: the lease is lost, the job retries
        assert workers(url)[0]["state"] == "lost"
        assert client.claim(worker_id, 1.0) is not None  # contact again: a second attempt
        failed = wait_job(url, job_id, {"failed"})
        assert (failed["error_code"], failed["attempts"]) == ("worker_timeout", 2)
        assert httpx.get(f"{url}/v1/benchmarks").json()["total"] == 0
        assert httpx.get(f"{url}/health").json() == {"status": "ok"}


def test_worker_killed_mid_attempt_is_retried_when_it_comes_back(reaper):
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        first = worker_process(url, delay=0.15, name="first")
        reaper.append(first)
        assert idle_worker(url)
        job_id = start_job(url, measured_runs=30, warmup_runs=0)
        assert wait_for(lambda: workers(url)[0]["state"] == "busy", 20)
        first.kill()
        second = worker_process(url, delay=0.0, name="second")
        reaper.append(second)
        done = wait_job(url, job_id, {"completed", "failed"}, timeout=40)
        assert done["status"] == "completed" and done["attempts"] == 2
        assert httpx.get(f"{url}/v1/benchmarks").json()["total"] == 1
        assert httpx.get(f"{url}/health").json() == {"status": "ok"}


def test_api_restart_mid_attempt_the_worker_re_registers_and_the_job_is_interrupted(
    reaper, tmp_path
):
    port, db = free_port(), tmp_path / "restart.db"
    url = f"http://127.0.0.1:{port}"
    first_api = api_process(port, db)
    reaper.append(first_api)
    with worker_thread(url, delay=0.1, name="survivor"):
        assert idle_worker(url)
        job_id = start_job(url, measured_runs=60, warmup_runs=0)
        assert wait_for(lambda: workers(url)[0]["state"] == "busy", 10)
        first_api.kill()
        first_api.wait(10)
        second_api = api_process(port, db)
        reaper.append(second_api)
        assert idle_worker(url), "the worker did not re-register after the restart"
        old = job(url, job_id)
        assert (old["status"], old["error_code"]) == ("failed", "interrupted")
        fresh = wait_job(url, start_job(url), {"completed"})
        assert fresh["attempts"] == 1


def test_sigterm_while_idle_deregisters_and_exits_zero(reaper):
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        proc = worker_process(url)
        reaper.append(proc)
        assert idle_worker(url)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(15) == 0
        assert workers(url) == []


def test_sigterm_while_busy_finishes_within_the_drain_time(reaper):
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        proc = worker_process(url, delay=0.2, drain=30.0)
        reaper.append(proc)
        assert idle_worker(url)
        job_id = start_job(url, measured_runs=10, warmup_runs=0)
        assert wait_for(lambda: workers(url)[0]["state"] == "busy", 10)
        proc.send_signal(signal.SIGTERM)
        assert wait_for(lambda: workers(url)[0]["state"] == "draining", 10)
        assert wait_job(url, job_id, {"completed"})["attempts"] == 1
        assert proc.wait(20) == 0


def test_sigterm_past_the_drain_time_releases_the_attempt(reaper):
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        proc = worker_process(url, delay=0.3, drain=0.5)
        reaper.append(proc)
        assert idle_worker(url)
        job_id = start_job(url, measured_runs=40, warmup_runs=0)
        assert wait_for(lambda: workers(url)[0]["state"] == "busy", 10)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(20) == 0
        failed = wait_job(url, job_id, {"failed"}, timeout=20)
        assert failed["error_code"] == "worker_unavailable"  # nobody left to take the retry
        assert httpx.get(f"{url}/v1/benchmarks").json()["total"] == 0


def test_startup_refusals_are_fixed_messages_without_the_token(capsys):
    cases = [
        Settings(_env_file=None, worker_token=None),
        Settings(_env_file=None, worker_token=SHORT),
        Settings(_env_file=None, worker_token=TOKEN, worker_api_url=INSECURE),
        Settings(_env_file=None, worker_token=TOKEN, worker_api_url="file:///etc/passwd"),
    ]
    for settings in cases:
        assert worker_main(settings=settings, stop=threading.Event()) == 2
    shown = capsys.readouterr().err
    assert TOKEN not in shown and "example.invalid" not in shown and SHORT not in shown
    assert shown.count("error:") == 4


def test_the_worker_refuses_to_start_when_the_api_rejects_its_token():
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        settings = Settings(_env_file=None, worker_api_url=url, worker_token="z" * 40)

        def factory():
            return (
                MeasureBenchmark(
                    FakeModelExecution(), FakeEnvironmentProbe(), settings.to_model_spec()
                ),
                "fake",
                "1",
            )

        assert worker_main(settings=settings, measurer_factory=factory, stop=threading.Event()) == 2


def test_marker_prompt_is_absent_from_database_logs_public_routes_and_worker_output(
    reaper, caplog, monkeypatch
):
    caplog.set_level("DEBUG")
    db = Path(os.environ["INFERX_DATABASE_URL"].removeprefix("sqlite:///"))
    with running_server(FakeModelExecution(), **API_SETTINGS) as (url, _):
        proc = worker_process(url)
        reaper.append(proc)
        assert idle_worker(url)
        job_id = start_job(url)
        done = wait_job(url, job_id, {"completed"})
        public = " ".join(
            [
                httpx.get(f"{url}/v1/workers").text,
                httpx.get(f"{url}/v1/benchmarks/jobs").text,
                httpx.get(f"{url}/v1/benchmarks/{done['benchmark_id']}").text,
                httpx.get(f"{url}/v1/observability/summary").text,
                httpx.get(f"{url}/v1/observability/events").text,
            ]
        )
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=20)
    on_disk = b"".join(p.read_bytes() for p in db.parent.iterdir() if p.name.startswith(db.name))
    assert on_disk and MARKER.encode() not in on_disk
    assert MARKER not in public and MARKER not in caplog.text
    assert MARKER not in out + err and TOKEN not in out + err + caplog.text + public
