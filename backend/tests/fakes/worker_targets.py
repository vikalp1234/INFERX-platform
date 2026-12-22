"""Module-level worker targets for the subprocess adapter tests (``spawn`` needs picklable ones).

Each takes the child end of the pipe. They run in a real child process.
"""

import os
import time
from dataclasses import replace
from multiprocessing.connection import Connection

from app.adapters.outbound.worker.child import serve
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.domain.exceptions import ModelLoadError
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
BEAT_S = 0.05


def _real(_task=None) -> MeasureBenchmark:
    execution = FakeModelExecution(generate_delay_s=0.02)
    execution.load(SPEC)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)


def normal(conn: Connection) -> None:
    serve(conn, _real, BEAT_S)


class _Dies:
    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        on_progress(1, task.measured_runs)
        time.sleep(0.1)
        os._exit(1)


def exits_mid_run(conn: Connection) -> None:
    serve(conn, lambda _t: _Dies(), BEAT_S)


def silent(conn: Connection) -> None:
    conn.recv()  # take the task, then say nothing at all
    time.sleep(60)


class _Stuck:
    """Alive (heartbeats continue) but never finishes and never looks at cancel."""

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        time.sleep(60)


def stuck_ignores_cancel(conn: Connection) -> None:
    serve(conn, lambda _t: _Stuck(), BEAT_S)


def slow_load(conn: Connection) -> None:
    def factory(_task=None):
        time.sleep(60)
        return _real()

    serve(conn, factory, BEAT_S)


def short_load(conn: Connection) -> None:
    def factory(_task=None):
        time.sleep(0.4)
        return _real()

    serve(conn, factory, BEAT_S)


def load_fails(conn: Connection) -> None:
    def factory(_task=None):
        raise ModelLoadError("model could not be loaded")

    serve(conn, factory, BEAT_S)


class _Unpicklable:
    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        record = _real().run(task, cancel, on_progress)
        return replace(record, environment={"bad": lambda: None})


def result_cannot_be_sent(conn: Connection) -> None:
    serve(conn, lambda _t: _Unpicklable(), BEAT_S)


def rare_heartbeat(conn: Connection) -> None:
    serve(conn, _real, 3600.0)  # only the pipe reader can notice that the parent is gone


def slow_normal(conn: Connection) -> None:
    def factory(_task=None):
        execution = FakeModelExecution(generate_delay_s=0.6)
        execution.load(SPEC)
        return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)

    serve(conn, factory, BEAT_S)


def e2e(conn: Connection, generate_delay_s: float = 0.05, n_pieces: int = 60) -> None:
    """The browser end-to-end tests' worker: same fake model and delays as the API's own."""

    def factory(_task=None):
        execution = FakeModelExecution(n_pieces=n_pieces, generate_delay_s=generate_delay_s)
        execution.load(SPEC)
        return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)

    serve(conn, factory, BEAT_S)


def loads_task_precision(conn: Connection) -> None:
    """Builds the engine from the task, as the real worker does."""
    from app.application.services.precision_probe import PrecisionAwareProbe

    def factory(task):
        execution = FakeModelExecution(generate_delay_s=0.02)
        execution.load(SPEC, task.precision or "checkpoint")
        probe = PrecisionAwareProbe(FakeEnvironmentProbe(), execution)
        return MeasureBenchmark(execution, probe, SPEC)

    serve(conn, factory, BEAT_S)


class _DistinctiveIds(FakeModelExecution):
    """Output ids that no other number in a response or row can be mistaken for."""

    def _ids(self, n: int) -> tuple[int, ...]:
        return tuple(918273 + i for i in range(n))


def distinctive_ids(conn: Connection) -> None:
    from app.application.services.precision_probe import PrecisionAwareProbe

    def factory(task):
        execution = _DistinctiveIds(generate_delay_s=0.01)
        execution.load(SPEC, task.precision or "checkpoint")
        probe = PrecisionAwareProbe(FakeEnvironmentProbe(), execution)
        return MeasureBenchmark(execution, probe, SPEC)

    serve(conn, factory, BEAT_S)
