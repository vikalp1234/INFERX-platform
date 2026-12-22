"""Run one benchmark attempt in a child process (``spawn``), supervised over a pipe.

The prompt travels over the in-memory pipe and is never written anywhere. The parent ends the
attempt when the child exits without a result (``WorkerCrashedError``), goes silent for
``heartbeat_timeout_s`` (retryable ``WorkerTimeoutError``) or runs past ``job_timeout_s``
(non-retryable). A cancel is passed on; a child that has not stopped ``cancel_grace_s`` later
is killed. The child is always reaped before ``run`` returns.
"""

import contextlib
import logging
import multiprocessing
import re
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Connection

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import OutputCallback
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.exceptions import (
    RequestCancelledError,
    WorkerCrashedError,
    WorkerFailedError,
    WorkerTimeoutError,
)

logger = logging.getLogger(__name__)

_POLL_S = 0.05
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")


def safe_worker_code(value: object) -> str:
    """A code the worker reported, kept only if it has the shape of our stable error codes."""
    if isinstance(value, str) and _CODE.fullmatch(value):
        return value
    return "internal_error"


class SubprocessBenchmarkWorker:
    def __init__(
        self,
        target: Callable[[Connection], None],
        heartbeat_timeout_s: float,
        job_timeout_s: float,
        cancel_grace_s: float,
    ) -> None:
        self._target = target
        self._heartbeat_timeout_s = heartbeat_timeout_s
        self._job_timeout_s = job_timeout_s
        self._cancel_grace_s = cancel_grace_s

    def run(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_output: OutputCallback | None = None,
    ) -> BenchmarkRecord:
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=True)
        process = ctx.Process(target=self._target, args=(child,), daemon=True)
        process.start()
        child.close()
        try:
            return self._supervise(parent, process, task, cancel, on_progress, on_output)
        finally:
            self._reap(parent, process)

    def _supervise(
        self,
        parent: Connection,
        process: multiprocessing.process.BaseProcess,
        task: BenchmarkTask,
        cancel: threading.Event | None,
        on_progress: Callable[[int, int], None] | None,
        on_output: OutputCallback | None,
    ) -> BenchmarkRecord:
        try:
            parent.send(("task", task))
        except (OSError, ValueError) as exc:
            raise WorkerCrashedError("worker ended before it received the task") from exc
        started = last_heard = time.monotonic()
        cancel_sent_at: float | None = None
        while True:
            now = time.monotonic()
            if cancel is not None and cancel.is_set() and cancel_sent_at is None:
                cancel_sent_at = now
                with contextlib.suppress(OSError, ValueError):
                    parent.send(("cancel",))  # if the child is gone, the next poll reports it
            if cancel_sent_at is not None and now - cancel_sent_at > self._cancel_grace_s:
                raise RequestCancelledError("worker did not stop in time and was killed")
            if now - started > self._job_timeout_s:
                raise WorkerTimeoutError("worker exceeded the job time limit", retryable=False)
            if now - last_heard > self._heartbeat_timeout_s:
                raise WorkerTimeoutError("worker stopped sending heartbeats", retryable=True)
            try:
                if parent.poll(_POLL_S):
                    message = parent.recv()
                elif not process.is_alive():
                    raise WorkerCrashedError("worker exited without a result")
                else:
                    continue
            except (EOFError, OSError) as exc:
                raise WorkerCrashedError("worker exited without a result") from exc
            except WorkerCrashedError:
                raise
            except Exception as exc:  # a message the parent could not read
                logger.error("worker_message_unreadable", extra={"error_type": type(exc).__name__})
                raise WorkerFailedError("internal_error") from exc
            last_heard = time.monotonic()
            kind = message[0]
            if kind == "progress" and on_progress is not None:
                on_progress(message[1], message[2])
            elif kind == "output":
                ids, same = self._output_message(message)
                if on_output is not None:
                    on_output(ids, same)
            elif kind == "result":
                record: BenchmarkRecord = message[1]
                return record
            elif kind == "error":
                raise WorkerFailedError(safe_worker_code(message[1]))

    @staticmethod
    def _output_message(message: tuple[object, ...]) -> tuple[tuple[int, ...], bool]:
        """Check the shape of an ``output`` message; the child's data is not trusted blindly."""
        if (
            len(message) == 3
            and isinstance(message[1], tuple)
            and all(isinstance(i, int) and not isinstance(i, bool) for i in message[1])
            and isinstance(message[2], bool)
        ):
            return message[1], message[2]
        logger.error("worker_message_unreadable", extra={"error_type": "BadOutputMessage"})
        raise WorkerFailedError("internal_error")

    @staticmethod
    def _reap(parent: Connection, process: multiprocessing.process.BaseProcess) -> None:
        with contextlib.suppress(OSError):
            parent.close()
        process.join(1.0)  # a finished child exits on its own
        if process.is_alive():
            process.kill()
            process.join(5.0)
