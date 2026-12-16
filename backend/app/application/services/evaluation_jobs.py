"""In-process background evaluation jobs: start, poll, list, cancel.

Mirrors ``BenchmarkJobs``: one job at a time (the slot is shared with benchmarks and
experiments), a daemon thread calling ``RunEvaluation.execute`` with a cancel event, cooperative
cancel that takes effect before the next item, jobs in memory only (a restart loses an in-flight
job) and at most ``max_retained`` finished jobs kept. Only the finished record is persisted.
"""

import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.dto.benchmark_job import JobStatus
from app.application.dto.evaluation_job import EvaluationJobView
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.use_cases.run_evaluation import RunEvaluation
from app.domain.evaluation.dataset import Dataset
from app.domain.exceptions import (
    EvaluationJobNotFoundError,
    ModelNotLoadedError,
    OverloadedError,
    RequestCancelledError,
)
from app.domain.inference.generation import GenerationConfig

logger = logging.getLogger(__name__)


class _Job:
    def __init__(self, job_id: str, created_at: datetime, label: str | None, total: int) -> None:
        self.job_id = job_id
        self.created_at = created_at
        self.label = label
        self.total = total
        self.completed = 0
        self.status: JobStatus = "queued"
        self.evaluation_id: str | None = None
        self.error_code: str | None = None
        self.cancel = threading.Event()
        self.done = threading.Event()

    def view(self) -> EvaluationJobView:
        return EvaluationJobView(
            job_id=self.job_id,
            status=self.status,
            created_at=self.created_at,
            label=self.label,
            completed_items=self.completed,
            total_items=self.total,
            evaluation_id=self.evaluation_id,
            error_code=self.error_code,
        )

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running")


class EvaluationJobs:
    def __init__(
        self,
        runner: RunEvaluation,
        max_retained: int = 20,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        slot: ExclusiveJobSlot | None = None,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._slot = slot or ExclusiveJobSlot()
        self._runner = runner
        self._max_retained = max_retained
        self._clock = clock
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()

    def start(
        self, dataset: Dataset, evaluator_name: str, config: GenerationConfig, label: str | None
    ) -> EvaluationJobView:
        self._runner.validate(dataset, evaluator_name, config, label)
        with self._lock:
            if not self._slot.try_acquire():
                raise OverloadedError("an evaluation or benchmark is already running")
            job = _Job(uuid.uuid4().hex, self._clock(), label, len(dataset.items))
            self._jobs[job.job_id] = job
            self._evict()
        try:
            thread = threading.Thread(
                target=self._work,
                args=(job, dataset, evaluator_name, config, label),
                name="inferx-evaluation-job",
                daemon=True,
            )
            thread.start()
        except BaseException:
            self._slot.release()
            raise
        return job.view()

    def get(self, job_id: str) -> EvaluationJobView:
        return self._find(job_id).view()

    def list(self) -> list[EvaluationJobView]:
        with self._lock:
            return [job.view() for job in reversed(self._jobs.values())]

    def cancel(self, job_id: str) -> EvaluationJobView:
        job = self._find(job_id)
        if job.active:
            job.cancel.set()
        return job.view()

    def cancel_all(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                if job.active:
                    job.cancel.set()

    def wait_idle(self, timeout_s: float) -> bool:
        with self._lock:
            active = [job for job in self._jobs.values() if job.active]
        deadline = threading.Event()
        timer = threading.Timer(timeout_s, deadline.set)
        timer.start()
        try:
            for job in active:
                while not job.done.is_set() and not deadline.is_set():
                    job.done.wait(0.02)
        finally:
            timer.cancel()
        return all(job.done.is_set() for job in active)

    def _find(self, job_id: str) -> _Job:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise EvaluationJobNotFoundError("evaluation job not found")
        return job

    def _evict(self) -> None:
        finished = [job_id for job_id, job in self._jobs.items() if not job.active]
        for job_id in finished[: max(0, len(finished) - self._max_retained)]:
            del self._jobs[job_id]

    def _work(
        self,
        job: _Job,
        dataset: Dataset,
        evaluator_name: str,
        config: GenerationConfig,
        label: str | None,
    ) -> None:
        job.status = "running"
        final: JobStatus = "failed"

        def progress(done: int, _total: int) -> None:
            job.completed = done

        try:
            record = self._runner.execute(
                dataset, evaluator_name, config, label, job.cancel, progress
            )
            job.evaluation_id = record.evaluation_id
            job.error_code = record.error_code
            final = record.status
        except RequestCancelledError:
            final = "cancelled"  # cancelled while still queued for the model
        except ModelNotLoadedError:
            job.error_code = "model_not_loaded"
        except OverloadedError:
            job.error_code = "overloaded"
        except Exception as exc:
            logger.error("evaluation_job_failed", extra={"error_type": type(exc).__name__})
            job.error_code = getattr(exc, "code", "internal_error")
        finally:
            # Free the slot before the job reads as finished, so a client that sees the
            # terminal status can always start the next job.
            self._slot.release()
            job.status = final
            self._metrics.increment("jobs_total", {"kind": "evaluation", "status": final})
            job.done.set()
            with self._lock:
                self._evict()
