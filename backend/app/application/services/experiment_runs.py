"""Background experiment runs: start, poll, list, cancel.

A run is one daemon thread that executes the experiment's points one after another through
``RunBenchmark.execute`` (every point is an ordinary ``inferx-bench-2`` record, tagged with
the experiment, run and point). The run row in the ``ExperimentRepository`` is the source of
truth; only the cancel/done events of *active* runs live in memory. A restart loses an
in-flight run: ``recover`` turns orphaned ``running`` rows into ``failed``/``interrupted``.

Prompt text exists only in this service's local variables and the worker thread's arguments:
sweep prompts are rebuilt from the stored recipe and never persisted, logged or returned.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from app.application.dto.experiment_tag import ExperimentTag
from app.application.dto.limits import InputLimits
from app.application.ports.outbound.experiment_repository import ExperimentRepository
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.use_cases.estimate_kv_cache import EstimateKvCache
from app.application.use_cases.experiment_catalog import ExperimentCatalog, verify_prompt
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    ExperimentRunNotFoundError,
    InvalidExperimentError,
    ModelNotLoadedError,
    OverloadedError,
    RequestCancelledError,
)
from app.domain.experiments.experiment import (
    Experiment,
    ExperimentRun,
    RunStatus,
    point_label,
)
from app.domain.experiments.sweep import build_sweep_prompt
from app.domain.inference.generation import GenerationConfig

logger = logging.getLogger(__name__)

RUN_THREAD_NAME = "inferx-experiment-run"


@dataclass(frozen=True)
class _Point:
    index: int
    label: str
    target_tokens: int | None
    observed_tokens: int | None
    prompt: str  # held in memory for the worker only


class _Active:
    def __init__(self) -> None:
        self.cancel = threading.Event()
        self.done = threading.Event()


class ExperimentRuns:
    def __init__(
        self,
        catalog: ExperimentCatalog,
        experiments: ExperimentRepository,
        runner: RunBenchmark,
        estimate_kv: EstimateKvCache,
        count_tokens: Callable[[str], int],
        limits: InputLimits,
        slot: ExclusiveJobSlot,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
        guard: CapabilityGuard | None = None,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._guard = guard
        self._catalog = catalog
        self._experiments = experiments
        self._runner = runner
        self._estimate_kv = estimate_kv
        self._count_tokens = count_tokens
        self._limits = limits
        self._slot = slot
        self._clock = clock
        self._id_factory = id_factory
        self._lock = threading.Lock()
        self._active: dict[str, tuple[str, _Active]] = {}  # run_id -> (experiment_id, events)

    def start(self, experiment_id: str, prompt: str | None) -> ExperimentRun:
        experiment = self._catalog.get(experiment_id)
        config = GenerationConfig(**experiment.config)  # type: ignore[arg-type]
        if self._guard is not None:
            self._guard.check_config(config)
            self._guard.require("token_timings")
            if experiment.kind == "context_sweep":
                self._guard.require("kv_cache_estimate")
        points = self._plan(experiment, config, prompt)
        run = ExperimentRun(
            run_id=self._id_factory(),
            experiment_id=experiment.experiment_id,
            created_at=self._clock(),
            finished_at=None,
            status="running",
            error_code=None,
            points_planned=len(points),
            points_done=0,
        )
        if not self._slot.try_acquire():
            raise OverloadedError("a benchmark or experiment is already running")
        active = _Active()
        # Active before the row exists, so a concurrent delete can never see a stored run
        # that is not marked active.
        with self._lock:
            self._active[run.run_id] = (experiment.experiment_id, active)
        try:
            self._experiments.add_run(run)
            threading.Thread(
                target=self._work,
                args=(experiment, config, run, points, active),
                name=RUN_THREAD_NAME,
                daemon=True,
            ).start()
        except BaseException:
            with self._lock:
                self._active.pop(run.run_id, None)
            self._slot.release()
            raise
        return run

    def get(self, run_id: str) -> ExperimentRun:
        run = self._experiments.get_run(run_id)
        if run is None:
            raise ExperimentRunNotFoundError("experiment run not found")
        return run

    def list(self, experiment_id: str) -> list[ExperimentRun]:
        self._catalog.get(experiment_id)
        return self._experiments.list_runs(experiment_id)

    def list_active(self) -> list[ExperimentRun]:
        """Runs executing in this process, newest first (at most one in practice)."""
        with self._lock:
            ids = list(self._active)
        rows = [self._experiments.get_run(i) for i in ids]
        found = [r for r in rows if r is not None]
        return sorted(found, key=lambda r: r.created_at, reverse=True)

    def cancel(self, run_id: str) -> ExperimentRun:
        run = self.get(run_id)
        with self._lock:
            entry = self._active.get(run_id)
        if entry is not None:
            entry[1].cancel.set()
        return run

    def cancel_all(self) -> None:
        with self._lock:
            for _, active in self._active.values():
                active.cancel.set()

    def wait_idle(self, timeout_s: float) -> bool:
        with self._lock:
            events = [active.done for _, active in self._active.values()]
        deadline = threading.Event()
        timer = threading.Timer(timeout_s, deadline.set)
        timer.start()
        try:
            for done in events:
                while not done.is_set() and not deadline.is_set():
                    done.wait(0.02)
        finally:
            timer.cancel()
        return all(done.is_set() for done in events)

    def is_active(self, experiment_id: str) -> bool:
        with self._lock:
            return any(eid == experiment_id for eid, _ in self._active.values())

    def recover(self) -> int:
        """Mark runs left ``running`` by a previous process as failed/interrupted."""
        return self._experiments.mark_interrupted(self._clock())

    def _plan(
        self, experiment: Experiment, config: GenerationConfig, prompt: str | None
    ) -> list[_Point]:
        """Validate everything that can be checked up front and build all prompts."""
        if experiment.kind == "repeat":
            if prompt is None:
                raise InvalidExperimentError("a repeat experiment run needs the prompt")
            verify_prompt(experiment, prompt)
            points = [_Point(0, point_label("repeat", None), None, None, prompt)]
        else:
            if prompt is not None:
                raise InvalidExperimentError("a context_sweep run does not take a prompt")
            points = []
            for index, target in enumerate(experiment.sweep_targets or ()):
                built = build_sweep_prompt(
                    target, self._count_tokens, experiment.sweep_filler or ""
                )
                if len(built.text) > self._limits.max_prompt_chars:
                    raise InvalidExperimentError(
                        f"sweep target {target} exceeds the prompt limit of "
                        f"{self._limits.max_prompt_chars} characters"
                    )
                points.append(
                    _Point(
                        index,
                        point_label("context_sweep", target),
                        target,
                        built.observed_tokens,
                        built.text,
                    )
                )
        for point in points:
            self._runner.validate(
                point.prompt, config, experiment.warmup_runs, experiment.measured_runs,
                experiment.name,
            )  # fmt: skip
        return points

    def _work(
        self,
        experiment: Experiment,
        config: GenerationConfig,
        run: ExperimentRun,
        points: list[_Point],
        active: _Active,
    ) -> None:
        status: RunStatus = "completed"
        error_code: str | None = None
        done = 0
        try:
            for point in points:
                if active.cancel.is_set():
                    status = "cancelled"
                    break
                kv_bytes = None
                if point.observed_tokens is not None:
                    kv_bytes = self._estimate_kv.execute(
                        point.observed_tokens + config.max_new_tokens
                    ).bytes
                tag = ExperimentTag(
                    experiment.experiment_id, run.run_id, point.index, point.label, kv_bytes
                )
                record = self._runner.execute(
                    point.prompt, config, experiment.warmup_runs, experiment.measured_runs,
                    experiment.name, active.cancel, tag=tag,
                )  # fmt: skip
                if record.status != "completed":
                    status = record.status  # "failed" or "cancelled"
                    error_code = record.error_code
                    break
                done += 1
                run = replace(run, points_done=done)
                self._experiments.update_run(run)
        except RequestCancelledError:
            status = "cancelled"  # cancelled while queued for the model
        except ModelNotLoadedError:
            status, error_code = "failed", "model_not_loaded"
        except OverloadedError:
            status, error_code = "failed", "overloaded"
        except Exception as exc:
            logger.error("experiment_run_failed", extra={"error_type": type(exc).__name__})
            status, error_code = "failed", getattr(exc, "code", "internal_error")
        finally:
            # Free the slot before the row reads as finished, so a client that sees the
            # terminal status can always start the next run. The run stays "active" (and its
            # experiment undeletable) until the terminal row is written.
            self._slot.release()
            self._metrics.increment("jobs_total", {"kind": "experiment", "status": status})
            try:
                self._experiments.update_run(
                    replace(
                        run,
                        status=status,
                        error_code=error_code,
                        points_done=done,
                        finished_at=self._clock(),
                    )
                )
            except Exception as exc:
                logger.error(
                    "experiment_run_finalize_failed", extra={"error_type": type(exc).__name__}
                )
            with self._lock:
                self._active.pop(run.run_id, None)
            active.done.set()
