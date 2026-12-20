"""In-process background benchmark jobs: start, poll, list, cancel.

One job runs at a time (the model serves one request at a time anyway). A job is a daemon thread
calling ``RunBenchmark.execute`` with a cancel event; cancel is cooperative and takes effect after
the current generation finishes. Live jobs are held in memory (at most ``max_retained`` finished
ones); their status is also written to the job repository, without any prompt text, so a restart
shows the job as ``failed``/``interrupted`` instead of losing it. A repository failure is logged
and never fails a job. The finished benchmark record is persisted by ``RunBenchmark``.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.dto.benchmark_job import JobStatus, JobView
from app.application.ports.outbound.benchmark_job_repository import BenchmarkJobRepository
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    BenchmarkJobNotFoundError,
    ModelNotLoadedError,
    OverloadedError,
    PersistenceUnavailableError,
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
        self.attempts = 0
        self.finished_at: datetime | None = None
        self.status: JobStatus = "queued"
        self.benchmark_id: str | None = None
        self.error_code: str | None = None
        self.cancel = threading.Event()
        self.done = threading.Event()

    def view(self) -> JobView:
        return JobView(
            job_id=self.job_id,
            status=self.status,
            created_at=self.created_at,
            label=self.label,
            completed_runs=self.completed,
            total_runs=self.total,
            benchmark_id=self.benchmark_id,
            error_code=self.error_code,
            attempts=self.attempts,
            finished_at=self.finished_at,
        )

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running")


class BenchmarkJobs:
    def __init__(
        self,
        runner: RunBenchmark,
        max_retained: int = 20,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        slot: ExclusiveJobSlot | None = None,
        metrics: MetricsPort | None = None,
        repository: BenchmarkJobRepository | None = None,
        preflight: Callable[[], None] | None = None,
    ) -> None:
        self._preflight = preflight
        self._repository = repository
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._slot = slot or ExclusiveJobSlot()
        self._runner = runner
        self._max_retained = max_retained
        self._clock = clock
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()

    def start(
        self,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
    ) -> JobView:
        self._runner.validate(prompt, config, warmup_runs, measured_runs, label)
        if self._preflight is not None:
            self._preflight()  # for example: is a worker connected? Fails before a job exists
        with self._lock:
            if not self._slot.try_acquire():
                raise OverloadedError("a benchmark is already running")
            job = _Job(uuid.uuid4().hex, self._clock(), label, measured_runs)
            self._jobs[job.job_id] = job
            self._evict()
        try:
            self._persist(job, add=True)
            # A new thread starts with an empty context: carry the request ID into it.
            thread = threading.Thread(
                target=contextvars.copy_context().run,
                args=(self._work, job, prompt, config, warmup_runs, measured_runs, label),
                name="inferx-benchmark-job",
                daemon=True,
            )
            thread.start()
        except BaseException:
            self._slot.release()
            raise
        return job.view()

    def get(self, job_id: str) -> JobView:
        try:
            return self._find(job_id).view()
        except BenchmarkJobNotFoundError:
            stored = self._stored_get(job_id)
            if stored is None:
                raise
            return stored

    def list(self) -> list[JobView]:
        with self._lock:
            live = [job.view() for job in reversed(self._jobs.values())]
        known = {view.job_id for view in live}
        stored = [v for v in self._stored_list() if v.job_id not in known]
        merged = sorted(live + stored, key=lambda v: (v.created_at, v.job_id), reverse=True)
        return merged[: self._max_retained]

    def recover(self) -> int:
        """Mark jobs a previous process left queued or running as ``failed``/``interrupted``."""
        if self._repository is None:
            return 0
        try:
            return self._repository.mark_interrupted(self._clock())
        except PersistenceUnavailableError:
            return 0

    def cancel(self, job_id: str) -> JobView:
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

    def _persist(self, job: _Job, add: bool = False) -> None:
        if self._repository is None:
            return
        try:
            (self._repository.add if add else self._repository.update)(job.view())
        except PersistenceUnavailableError:
            logger.error("benchmark_job_persist_failed")

    def _stored_get(self, job_id: str) -> JobView | None:
        if self._repository is None:
            return None
        try:
            return self._repository.get(job_id)
        except PersistenceUnavailableError:
            return None

    def _stored_list(self) -> list[JobView]:
        if self._repository is None:
            return []
        try:
            return self._repository.list(self._max_retained)
        except PersistenceUnavailableError:
            return []

    def _find(self, job_id: str) -> _Job:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise BenchmarkJobNotFoundError("benchmark job not found")
        return job

    def _evict(self) -> None:
        finished = [job_id for job_id, job in self._jobs.items() if not job.active]
        for job_id in finished[: max(0, len(finished) - self._max_retained)]:
            del self._jobs[job_id]

    def _work(
        self,
        job: _Job,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
    ) -> None:
        job.status = "running"
        self._persist(job)
        final: JobStatus = "failed"

        def progress(done: int, _total: int) -> None:
            job.completed = done

        def attempt(number: int) -> None:
            job.attempts = number
            job.completed = 0  # a retry starts from zero
            self._persist(job)

        try:
            record = self._runner.execute(
                prompt,
                config,
                warmup_runs,
                measured_runs,
                label,
                job.cancel,
                progress,
                on_attempt=attempt,
            )
            job.benchmark_id = record.benchmark_id
            job.error_code = record.error_code
            final = record.status
        except RequestCancelledError:
            final = "cancelled"  # cancelled while still queued for the model
        except ModelNotLoadedError:
            job.error_code = "model_not_loaded"
        except OverloadedError:
            job.error_code = "overloaded"
        except Exception as exc:
            logger.error("benchmark_job_failed", extra={"error_type": type(exc).__name__})
            job.error_code = getattr(exc, "code", "internal_error")
        finally:
            # Free the slot before the job reads as finished, so a client that sees the
            # terminal status can always start the next job.
            self._slot.release()
            job.status = final
            job.finished_at = self._clock()
            self._persist(job)
            self._metrics.increment("jobs_total", {"kind": "benchmark", "status": final})
            job.done.set()
            with self._lock:
                self._evict()
