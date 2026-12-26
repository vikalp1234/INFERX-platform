"""A ``BenchmarkWorkerPort`` backed by standalone workers registered with the broker."""

import threading
from collections.abc import Callable

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import OutputCallback
from app.application.services.worker_broker import WorkerBroker
from app.domain.benchmarks.benchmark import BenchmarkRecord


class RemoteBenchmarkWorker:
    def __init__(self, broker: WorkerBroker) -> None:
        self._broker = broker

    def run(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_output: OutputCallback | None = None,  # a remote worker never reports output
    ) -> BenchmarkRecord:
        return self._broker.run_attempt(task, cancel, on_progress)
