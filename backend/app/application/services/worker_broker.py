"""In-memory broker between benchmark jobs and standalone workers.

A job thread calls ``run_attempt``: it offers one task, waits for a worker to claim it and then
supervises the attempt (heartbeats, job time limit, cancel). Workers call the other methods
(through the internal HTTP routes). Everything lives in memory: the registry is not persisted,
and the prompt exists only in the pending task and the running attempt, never in a view.

States of a worker: ``idle`` (can claim), ``busy`` (holds an attempt), ``draining`` (asked to
stop, takes no new task) and ``lost`` (no contact; forgotten after ``forget_after_s``).
Any contact from a lost worker brings it back to ``idle``.
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.worker_view import WorkerInfo, WorkerState, WorkerView
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.exceptions import (
    ModelMismatchError,
    OverloadedError,
    RequestCancelledError,
    StaleAttemptError,
    WorkerCrashedError,
    WorkerFailedError,
    WorkerNotFoundError,
    WorkerTimeoutError,
    WorkerUnavailableError,
)
from app.domain.models.model_spec import ModelSpec

_POLL_S = 0.02


@dataclass(frozen=True)
class BrokerConfig:
    heartbeat_timeout_s: float
    job_timeout_s: float
    cancel_grace_s: float
    claim_wait_s: float = 10.0
    max_workers: int = 16
    forget_after_s: float = 300.0


@dataclass(frozen=True)
class ClaimedTask:
    attempt_id: str
    task: BenchmarkTask


@dataclass(frozen=True)
class HeartbeatReply:
    cancel: bool


class _Worker:
    def __init__(self, worker_id: str, info: WorkerInfo, now: float) -> None:
        self.worker_id = worker_id
        self.info = info
        self.started_at = datetime.now(UTC)
        self.last_contact = now
        self.lost = False
        self.draining = False
        self.attempt: _Attempt | None = None
        self.jobs_completed = 0
        self.jobs_failed = 0
        self.last_error_code: str | None = None


class _Attempt:
    def __init__(self, task: BenchmarkTask, now: float) -> None:
        self.attempt_id = uuid.uuid4().hex
        self.task = task
        self.offered_at = now
        self.claimed_by: str | None = None
        self.claimed_at = 0.0
        self.progress = 0
        self.cancel_requested = False
        self.dead = False  # the supervising thread gave up on it: nothing more is accepted
        self.outcome: tuple[str, object] | None = (
            None  # ("result", record) | ("error", code) | ("release", None)
        )


class WorkerBroker:
    def __init__(
        self,
        config: BrokerConfig,
        expected: ModelSpec,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._expected = expected
        self._clock = clock
        self._cond = threading.Condition()
        self._workers: dict[str, _Worker] = {}
        self._current: _Attempt | None = None  # offered or running; one at a time

    # ---- worker-facing -------------------------------------------------------------------

    def register(self, info: WorkerInfo) -> WorkerView:
        if info.model_id != self._expected.model_id or info.revision != self._expected.revision:
            raise ModelMismatchError("worker model or revision differs from the API's")
        with self._cond:
            now = self._clock()
            self._expire(now)
            if len(self._workers) >= self._config.max_workers:
                self._evict_one_lost()  # a crash-looping worker must not lock the others out
            if len(self._workers) >= self._config.max_workers:
                raise OverloadedError("too many registered workers")
            worker = _Worker(uuid.uuid4().hex, info, now)
            self._workers[worker.worker_id] = worker
            self._cond.notify_all()
            return self._view(worker, now)

    def deregister(self, worker_id: str) -> None:
        with self._cond:
            worker = self._get(worker_id)
            attempt = worker.attempt
            if attempt is not None and attempt.outcome is None:
                attempt.outcome = ("release", None)
            del self._workers[worker_id]
            self._cond.notify_all()

    def request_drain(self, worker_id: str) -> None:
        with self._cond:
            worker = self._get(worker_id)
            worker.draining = True
            self._cond.notify_all()

    def touch(self, worker_id: str) -> None:
        """Count a sign of life from a worker that is not claiming (for example an idle ping)."""
        with self._cond:
            self._contact(self._get(worker_id))

    def claim(self, worker_id: str) -> ClaimedTask | None:
        deadline = self._clock() + self._config.claim_wait_s
        with self._cond:
            worker = self._get(worker_id)
            held = worker.attempt
            if held is not None and held.outcome is None and not held.dead:
                held.outcome = ("release", None)  # a worker asking for work dropped its attempt
            while True:
                now = self._clock()
                self._contact(worker)
                if worker.draining:
                    return None
                attempt = self._current
                if (
                    attempt is not None
                    and attempt.claimed_by is None
                    and not attempt.dead
                    and worker.attempt is None
                ):
                    attempt.claimed_by = worker_id
                    attempt.claimed_at = now
                    worker.attempt = attempt
                    self._cond.notify_all()
                    return ClaimedTask(attempt.attempt_id, attempt.task)
                remaining = deadline - now
                if remaining <= 0:
                    return None
                self._cond.wait(min(remaining, _POLL_S * 5))
                if worker_id not in self._workers:
                    raise WorkerNotFoundError("worker not found")

    def heartbeat(self, worker_id: str, attempt_id: str, completed_runs: int) -> HeartbeatReply:
        with self._cond:
            worker, attempt = self._owned(worker_id, attempt_id)
            self._contact(worker)
            attempt.progress = max(attempt.progress, int(completed_runs))
            self._cond.notify_all()
            return HeartbeatReply(cancel=attempt.cancel_requested)

    def submit_result(self, worker_id: str, attempt_id: str, record: BenchmarkRecord) -> None:
        with self._cond:
            worker, attempt = self._owned(worker_id, attempt_id)
            self._contact(worker)
            attempt.progress = max(attempt.progress, len(record.observations))
            attempt.outcome = ("result", record)
            if record.status == "failed":
                worker.jobs_failed += 1
                worker.last_error_code = record.error_code
            else:
                worker.jobs_completed += 1
            self._cond.notify_all()

    def submit_error(self, worker_id: str, attempt_id: str, code: str) -> None:
        with self._cond:
            worker, attempt = self._owned(worker_id, attempt_id)
            self._contact(worker)
            attempt.outcome = ("error", code)
            worker.jobs_failed += 1
            worker.last_error_code = code
            self._cond.notify_all()

    def release(self, worker_id: str, attempt_id: str) -> None:
        with self._cond:
            worker, attempt = self._owned(worker_id, attempt_id)
            self._contact(worker)
            attempt.outcome = ("release", None)
            self._cond.notify_all()

    def current_task(self, worker_id: str, attempt_id: str) -> BenchmarkTask:
        """The task of the worker's current attempt, for checking its result against it."""
        with self._cond:
            return self._owned(worker_id, attempt_id)[1].task

    def require_idle(self) -> None:
        """Fail fast (``WorkerUnavailableError``) when no worker is connected and idle."""
        if not self.has_idle():
            raise WorkerUnavailableError("no benchmark worker is connected and idle")

    # ---- views ---------------------------------------------------------------------------

    def list_workers(self) -> list[WorkerView]:
        with self._cond:
            now = self._clock()
            self._expire(now)
            return [self._view(w, now) for w in self._workers.values()]

    def get_worker(self, worker_id: str) -> WorkerView:
        with self._cond:
            now = self._clock()
            self._expire(now)
            return self._view(self._get(worker_id), now)

    def has_idle(self) -> bool:
        with self._cond:
            self._expire(self._clock())
            return any(self._state(w) == "idle" for w in self._workers.values())

    # ---- job-facing ----------------------------------------------------------------------

    def run_attempt(
        self,
        task: BenchmarkTask,
        cancel: threading.Event | None,
        on_progress: Callable[[int, int], None] | None,
    ) -> BenchmarkRecord:
        deadline = self._clock() + self._config.heartbeat_timeout_s
        with self._cond:
            # An idle worker is needed. A retry may arrive just before a restarted worker makes
            # contact again, so wait up to the heartbeat timeout; the job start itself fails fast
            # (see ``has_idle``).
            while True:
                now = self._clock()
                self._expire(now)
                if self._current is not None:
                    raise WorkerUnavailableError("a benchmark attempt is already in progress")
                if any(self._state(w) == "idle" for w in self._workers.values()):
                    break
                if cancel is not None and cancel.is_set():
                    raise RequestCancelledError("cancelled while waiting for a worker")
                if now >= deadline:
                    raise WorkerUnavailableError("no benchmark worker is connected and idle")
                self._cond.wait(_POLL_S)
            attempt = _Attempt(task, now)
            self._current = attempt
            self._cond.notify_all()
        reported = 0
        cancel_at: float | None = None
        try:
            while True:
                with self._cond:
                    now = self._clock()
                    self._expire(now)
                    if cancel is not None and cancel.is_set() and cancel_at is None:
                        attempt.cancel_requested = True
                        cancel_at = now
                    worker = self._workers.get(attempt.claimed_by) if attempt.claimed_by else None
                    outcome = attempt.outcome
                    progress = attempt.progress
                    failure = None
                    if outcome is None:
                        failure = self._check_limits(attempt, worker, now, cancel_at)
                    if outcome is None and failure is None:
                        self._cond.wait(_POLL_S)
                if progress > reported and on_progress is not None:
                    reported = progress
                    on_progress(progress, task.measured_runs)
                if outcome is not None:
                    return self._finish(attempt, outcome)
                if failure is not None:
                    raise failure
        finally:
            with self._cond:
                attempt.dead = True
                worker = self._workers.get(attempt.claimed_by) if attempt.claimed_by else None
                if worker is not None and worker.attempt is attempt:
                    worker.attempt = None
                if self._current is attempt:
                    self._current = None
                self._cond.notify_all()

    # ---- internals (all called with the condition held) -----------------------------------

    def _finish(self, attempt: _Attempt, outcome: tuple[str, object]) -> BenchmarkRecord:
        kind, value = outcome
        if kind == "result" and isinstance(value, BenchmarkRecord):
            return value
        if kind == "error":
            raise WorkerFailedError(str(value))
        raise WorkerCrashedError("worker released the attempt")

    def _check_limits(
        self, attempt: _Attempt, worker: _Worker | None, now: float, cancel_at: float | None
    ) -> Exception | None:
        cfg = self._config
        if attempt.claimed_by is None:
            if cancel_at is not None:
                return RequestCancelledError("cancelled before a worker claimed the task")
            if now - attempt.offered_at > cfg.heartbeat_timeout_s:
                return WorkerTimeoutError("no worker claimed the task in time", retryable=True)
            return None
        if cancel_at is not None and now - cancel_at > cfg.cancel_grace_s:
            self._declare_lost(worker, attempt, "request_cancelled")
            return RequestCancelledError("worker did not stop in time")
        if now - attempt.claimed_at > cfg.job_timeout_s:
            self._declare_lost(worker, attempt, "worker_timeout")
            return WorkerTimeoutError("worker exceeded the job time limit", retryable=False)
        if worker is None or now - worker.last_contact > cfg.heartbeat_timeout_s:
            self._declare_lost(worker, attempt, "worker_timeout")
            return WorkerTimeoutError("worker stopped sending heartbeats", retryable=True)
        return None

    def _declare_lost(self, worker: _Worker | None, attempt: _Attempt, code: str) -> None:
        attempt.dead = True
        if worker is not None:
            worker.lost = True
            worker.jobs_failed += 1
            worker.last_error_code = code

    def _owned(self, worker_id: str, attempt_id: str) -> tuple[_Worker, _Attempt]:
        worker = self._get(worker_id)
        attempt = worker.attempt
        if (
            attempt is None
            or attempt.attempt_id != attempt_id
            or attempt.dead
            or attempt.outcome is not None
            or attempt.claimed_by != worker_id
        ):
            raise StaleAttemptError("attempt is no longer current")
        return worker, attempt

    def _get(self, worker_id: str) -> _Worker:
        worker = self._workers.get(worker_id)
        if worker is None:
            raise WorkerNotFoundError("worker not found")
        return worker

    def _contact(self, worker: _Worker) -> None:
        worker.last_contact = self._clock()
        worker.lost = False

    def _expire(self, now: float) -> None:
        for worker_id, worker in list(self._workers.items()):
            silent = now - worker.last_contact
            if worker.attempt is None and silent > self._config.heartbeat_timeout_s:
                worker.lost = True
            if worker.lost and silent > self._config.forget_after_s:
                del self._workers[worker_id]

    def _evict_one_lost(self) -> None:
        lost = [w for w in self._workers.values() if w.lost and w.attempt is None]
        if lost:
            del self._workers[min(lost, key=lambda w: w.last_contact).worker_id]

    def _state(self, worker: _Worker) -> WorkerState:
        if worker.lost:
            return "lost"
        if worker.draining:
            return "draining"
        return "busy" if worker.attempt is not None else "idle"

    def _view(self, worker: _Worker, now: float) -> WorkerView:
        info = worker.info
        attempt = worker.attempt
        return WorkerView(
            worker_id=worker.worker_id,
            name=info.name,
            state=self._state(worker),
            engine=info.engine,
            engine_version=info.engine_version,
            model_id=info.model_id,
            revision=info.revision,
            started_at=worker.started_at,
            last_contact_age_s=round(max(0.0, now - worker.last_contact), 1),
            current_attempt_id=None if attempt is None else attempt.attempt_id,
            jobs_completed=worker.jobs_completed,
            jobs_failed=worker.jobs_failed,
            last_error_code=worker.last_error_code,
        )
