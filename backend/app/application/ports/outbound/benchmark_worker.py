import threading
from collections.abc import Callable
from typing import Protocol

from app.application.dto.benchmark_task import BenchmarkTask
from app.domain.benchmarks.benchmark import BenchmarkRecord

# (output token ids of the first measured run, whether every measured run produced the same ids).
# The ids can be decoded back to text: they live in memory only and are never stored or logged.
OutputCallback = Callable[[tuple[int, ...], bool], None]


class BenchmarkWorkerPort(Protocol):
    """Measures one benchmark and returns the record. Never persists and never takes the gate.

    A set ``cancel`` event stops it before the next generation and returns the partial record
    as ``cancelled``. ``on_progress(done, total)`` counts measured runs of the current attempt;
    ``on_attempt(n)`` is called when attempt ``n`` starts (only wrappers that retry call it).
    When ``task.capture_output`` is set, ``on_output`` is called once after the measured runs.
    Failures of the worker itself raise ``WorkerCrashedError``, ``WorkerTimeoutError`` or
    ``WorkerFailedError``; a stop forced by cancel raises ``RequestCancelledError``.
    """

    def run(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_output: OutputCallback | None = None,
    ) -> BenchmarkRecord: ...
