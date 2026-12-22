"""The standalone benchmark worker program (``python -m app.worker``).

It keeps its model loaded, registers with the API, and loops: claim a task, measure it with
``MeasureBenchmark``, send heartbeats while it runs, report the record. It never touches the
database. Failures never crash the loop: an unreachable API is retried with a growing delay, a
lost lease abandons the attempt, a stale or unknown ID re-registers. A termination signal drains:
no new task, the running attempt gets ``worker_drain_timeout_s`` to finish, then it is released.
Messages printed here are fixed strings: no token, URL or prompt text.
"""

import logging
import re
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable
from urllib.parse import urlparse

from app.adapters.outbound.worker.child import error_code
from app.adapters.outbound.worker.http_client import (
    ApiUnreachableError,
    RegisterReply,
    UnauthorizedError,
    WorkerApiClient,
)
from app.adapters.worker_messages import encode_record
from app.application.dto.worker_view import WorkerInfo
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort
from app.application.ports.outbound.environment_probe import EnvironmentProbePort
from app.application.services.precision_probe import PrecisionAwareProbe
from app.application.services.resource_sampler import ResourceSampler
from app.application.services.worker_broker import ClaimedTask
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.bootstrap.worker_main import _Scoped
from app.domain.exceptions import (
    ModelMismatchError,
    OverloadedError,
    StaleAttemptError,
    WorkerNotFoundError,
)
from app.infrastructure.config.settings import Settings
from app.infrastructure.observability.logging import configure_logging
from app.infrastructure.runtime.psutil_resource_probe import PsutilResourceProbe
from app.infrastructure.runtime.system_environment_probe import SystemEnvironmentProbe

logger = logging.getLogger(__name__)

EXECUTION_LABEL = "remote_worker"
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
_NAME_CHARS = re.compile(r"[^A-Za-z0-9._-]")
_MAX_BACKOFF_S = 15.0

# (measurer, engine name, engine version)
MeasurerFactory = Callable[[], tuple[BenchmarkWorkerPort, str, str]]


def _refusal(settings: Settings) -> str | None:
    token = settings.worker_token
    if token is None or len(token.get_secret_value()) < 32:
        return "INFERX_WORKER_TOKEN must be set to at least 32 characters"
    parsed = urlparse(settings.worker_api_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "INFERX_WORKER_API_URL must be an http or https URL"
    if (
        parsed.scheme == "http"
        and parsed.hostname not in _LOOPBACK
        and not settings.worker_allow_insecure
    ):
        return (
            "refusing to send the worker token over plain http to a non-loopback host; "
            "use https or set INFERX_WORKER_ALLOW_INSECURE=true"
        )
    return None


class _RemoteProbe:
    """The usual environment facts, plus where and by whom the measuring happened."""

    def __init__(self, inner: EnvironmentProbePort, name: str) -> None:
        self._inner, self._name = inner, name

    def snapshot(self) -> dict[str, str]:
        return {**self._inner.snapshot(), "execution": EXECUTION_LABEL, "worker": self._name}


def _real_factory(settings: Settings, name: str) -> MeasurerFactory:
    def build() -> tuple[BenchmarkWorkerPort, str, str]:
        from app.bootstrap.container import _build_execution  # the engine registry

        execution = _build_execution(settings)
        spec = settings.to_model_spec()
        execution.load(spec, settings.model_precision)
        caps = execution.capabilities()
        system = PrecisionAwareProbe(
            SystemEnvironmentProbe(settings.device, caps.engine, caps.engine_version), execution
        )
        sampler = ResourceSampler(PsutilResourceProbe(), settings.resource_sample_interval_ms)
        measurer = MeasureBenchmark(execution, _RemoteProbe(system, name), spec, sampler=sampler)
        return _Scoped(measurer), caps.engine, caps.engine_version

    return build


def _sleep(stop: threading.Event, seconds: float) -> None:
    stop.wait(seconds)


def main(
    argv: list[str] | None = None,
    *,
    settings: Settings | None = None,
    measurer_factory: MeasurerFactory | None = None,
    client: WorkerApiClient | None = None,
    stop: threading.Event | None = None,
) -> int:
    settings = settings or Settings()
    reason = _refusal(settings)
    if reason is not None:
        print(f"error: {reason}", file=sys.stderr)
        return 2
    if stop is None:
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
    configure_logging(settings.log_level, sys.stderr)
    name = _NAME_CHARS.sub("-", settings.worker_name or socket.gethostname())[:64] or "worker"
    if not name[0].isalnum():
        name = "w" + name[:63]
    token = settings.worker_token
    assert token is not None  # noqa: S101 - _refusal checked it
    client = client or WorkerApiClient(settings.worker_api_url, token.get_secret_value())
    try:
        measurer, engine, engine_version = (measurer_factory or _real_factory(settings, name))()
    except Exception as exc:
        print(f"error: the model could not be loaded ({type(exc).__name__})", file=sys.stderr)
        return 2
    spec = settings.to_model_spec()
    info = WorkerInfo(name, engine, engine_version, spec.model_id, spec.revision)
    return _serve(client, info, measurer, settings, stop)


def _serve(
    client: WorkerApiClient,
    info: WorkerInfo,
    measurer: BenchmarkWorkerPort,
    settings: Settings,
    stop: threading.Event,
) -> int:
    delay = 1.0
    while not stop.is_set():
        try:
            reply = client.register(info)
        except UnauthorizedError:
            print("error: the API did not accept the worker token", file=sys.stderr)
            return 2
        except ModelMismatchError:
            print("error: this worker's model or revision differs from the API's", file=sys.stderr)
            return 2
        except (ApiUnreachableError, OverloadedError):
            logger.warning("worker_register_failed")
            _sleep(stop, delay)
            delay = min(delay * 2, _MAX_BACKOFF_S)
            continue
        delay = 1.0
        logger.info("worker_registered")
        outcome = _claim_loop(client, reply, measurer, settings, stop)
        if outcome == "fatal":
            return 2
    return 0


def _claim_loop(
    client: WorkerApiClient,
    reply: RegisterReply,
    measurer: BenchmarkWorkerPort,
    settings: Settings,
    stop: threading.Event,
) -> str:
    worker_id = reply.worker_id
    delay = 1.0
    while not stop.is_set():
        try:
            claimed = client.claim(worker_id, reply.claim_wait_s)
        except WorkerNotFoundError:
            return "reregister"  # the API forgot us (restart, or lost for too long)
        except UnauthorizedError:
            print("error: the API did not accept the worker token", file=sys.stderr)
            return "fatal"
        except (ApiUnreachableError, StaleAttemptError):
            _sleep(stop, delay)
            delay = min(delay * 2, _MAX_BACKOFF_S)
            continue
        delay = 1.0
        if claimed is not None:
            _run_attempt(client, reply, claimed, measurer, settings, stop)
    _leave(client, worker_id)
    return "stop"


def _leave(client: WorkerApiClient, worker_id: str) -> None:
    try:
        client.deregister(worker_id)
    except Exception:  # noqa: S110 - leaving is best effort
        logger.warning("worker_deregister_failed")


def _run_attempt(
    client: WorkerApiClient,
    reply: RegisterReply,
    claimed: ClaimedTask,
    measurer: BenchmarkWorkerPort,
    settings: Settings,
    stop: threading.Event,
) -> None:
    worker_id, attempt_id = reply.worker_id, claimed.attempt_id
    cancel, abandon, release, finished = (threading.Event() for _ in range(4))
    done = [0]

    def beat() -> None:
        last_ok = time.monotonic()
        drain_started: float | None = None
        while not finished.wait(reply.heartbeat_s):
            now = time.monotonic()
            if stop.is_set() and drain_started is None:
                drain_started = now
                try:
                    client.drain(worker_id)
                except Exception:  # noqa: S110
                    logger.warning("worker_drain_notice_failed")
            if drain_started is not None and now - drain_started > settings.worker_drain_timeout_s:
                release.set()
                cancel.set()
            try:
                if client.heartbeat(worker_id, attempt_id, done[0]):
                    cancel.set()
                last_ok = time.monotonic()
            except (StaleAttemptError, WorkerNotFoundError):
                abandon.set()
                cancel.set()
                return
            except UnauthorizedError:
                abandon.set()
                cancel.set()
                return
            except ApiUnreachableError:
                if now - last_ok > reply.heartbeat_timeout_s:
                    abandon.set()  # the API has stopped hearing us: it has given the attempt up
                    cancel.set()
                    return

    thread = threading.Thread(target=beat, name="inferx-worker-heartbeat", daemon=True)
    thread.start()
    record = None
    code: str | None = None
    try:
        record = measurer.run(claimed.task, cancel, lambda d, _t: done.__setitem__(0, d))
    except Exception as exc:
        code = error_code(exc)
        logger.error("worker_attempt_failed", extra={"error_type": type(exc).__name__})
    finally:
        finished.set()
        thread.join(5.0)
    if abandon.is_set():
        logger.warning("worker_attempt_abandoned")
        return
    try:
        if release.is_set():
            client.release(worker_id, attempt_id)
        elif code is not None:
            client.error(worker_id, attempt_id, code)
        elif record is not None:
            _send_result(client, worker_id, attempt_id, record)
    except (StaleAttemptError, WorkerNotFoundError):
        logger.warning("worker_attempt_stale")
    except Exception as exc:
        logger.error("worker_report_failed", extra={"error_type": type(exc).__name__})


def _send_result(client: WorkerApiClient, worker_id: str, attempt_id: str, record) -> None:  # type: ignore[no-untyped-def]
    payload = encode_record(record)
    for attempt in range(3):
        try:
            client.result(worker_id, attempt_id, payload)
            return
        except ApiUnreachableError:
            if attempt == 2:
                raise
            time.sleep(1.0)
