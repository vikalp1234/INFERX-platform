"""Bounded retries around a benchmark worker.

Only a worker that vanished (crash) or went silent (heartbeat timeout) is retried, from zero:
samples of a failed attempt are discarded, never merged. A model or generation error, the job
time limit and a cancel are final. At most ``max_attempts`` attempts, so at most one record.
"""

import logging
import threading
from collections.abc import Callable

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort, OutputCallback
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.exceptions import (
    RequestCancelledError,
    WorkerCrashedError,
    WorkerTimeoutError,
)

logger = logging.getLogger(__name__)


class RetryingBenchmarkWorker:
    def __init__(
        self,
        inner: BenchmarkWorkerPort,
        max_attempts: int = 2,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._inner = inner
        self._max_attempts = max(1, max_attempts)
        self._metrics: MetricsPort = metrics or NoopMetrics()

    def _count(self, outcome: str) -> None:
        self._metrics.increment("worker_attempts_total", {"outcome": outcome})

    @staticmethod
    def _log_failure(attempt: int, exc: Exception) -> None:
        # Type and attempt number only: never the message, which could echo worker output.
        logger.warning(
            "worker_attempt_failed", extra={"attempt": attempt, "error_type": type(exc).__name__}
        )

    def run(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_output: OutputCallback | None = None,
    ) -> BenchmarkRecord:
        attempt = 0
        while True:
            attempt += 1
            if cancel is not None and cancel.is_set() and attempt > 1:
                raise RequestCancelledError("cancelled before a retry")
            if on_attempt is not None:
                on_attempt(attempt)
            try:
                record = self._inner.run(task, cancel, on_progress, None, on_output)
            except WorkerCrashedError as exc:
                self._count("crashed")
                self._log_failure(attempt, exc)
                if attempt >= self._max_attempts:
                    raise
            except WorkerTimeoutError as exc:
                self._count("timeout")
                self._log_failure(attempt, exc)
                if not exc.retryable or attempt >= self._max_attempts:
                    raise
            except RequestCancelledError:
                self._count("cancelled")
                raise
            except Exception as exc:
                self._count("failed")
                self._log_failure(attempt, exc)
                raise
            else:
                self._count(record.status)
                return record
