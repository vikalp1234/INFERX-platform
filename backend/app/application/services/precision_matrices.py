"""Precision matrices: benchmark one prompt in several precisions, one after another.

``float32`` always runs first as the reference. Each variant is a normal benchmark (a record, so
the regression and cost routes work on it) measured by ``RunBenchmark`` in its own worker
process. The output token ids of each variant arrive in memory through ``on_output``, are
compared with the reference's, and only the agreement numbers are kept. The prompt lives in the
background thread's arguments until the last variant has run and is never stored.
"""

from __future__ import annotations

import contextvars
import hashlib
import logging
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from app.application.dto.matrix import (
    ACTIVE_MATRIX_STATUSES,
    MatrixRecord,
    MatrixStatus,
    VariantResult,
    settled,
)
from app.application.ports.outbound.matrix_repository import MatrixRepository
from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.benchmarks.agreement import compare_outputs
from app.domain.exceptions import (
    InvalidBenchmarkConfigError,
    MatrixLimitError,
    MatrixNotFoundError,
    MatrixRunningError,
    MatrixUnavailableError,
    ModelLoadingError,
    ModelNotLoadedError,
    OverloadedError,
    PersistenceUnavailableError,
    RequestCancelledError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.inference.precision import REFERENCE_PRECISION, validate_matrix_precisions

logger = logging.getLogger(__name__)

MAX_MATRICES = 50

# Errors that carry no ``code`` of their own.
_CODES: tuple[tuple[type[Exception], str], ...] = (
    (ModelNotLoadedError, "model_not_loaded"),
    (ModelLoadingError, "model_loading"),
    (OverloadedError, "overloaded"),
    (PersistenceUnavailableError, "persistence_unavailable"),
)


def _failure_code(exc: Exception) -> str:
    for kind, code in _CODES:
        if isinstance(exc, kind):
            return code
    return str(getattr(exc, "code", "internal_error"))


class _Live:
    def __init__(self, record: MatrixRecord) -> None:
        self.record = record
        self.cancel = threading.Event()
        self.done = threading.Event()

    @property
    def active(self) -> bool:
        return self.record.status in ACTIVE_MATRIX_STATUSES


class PrecisionMatrices:
    def __init__(
        self,
        runner: RunBenchmark,
        matrices: MatrixRepository,
        slot: ExclusiveJobSlot,
        enabled: bool,
        metrics: MetricsPort | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        delete_wait_s: float = 5.0,
    ) -> None:
        self._delete_wait_s = delete_wait_s
        self._runner = runner
        self._matrices = matrices
        self._slot = slot
        self._enabled = enabled
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._clock = clock
        self._lock = threading.Lock()
        self._live: dict[str, _Live] = {}

    def start(
        self,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
        precisions: Sequence[str],
    ) -> MatrixRecord:
        if not self._enabled:
            raise MatrixUnavailableError(
                "a precision matrix needs benchmark jobs in a worker process"
            )
        others = validate_matrix_precisions(precisions)
        if (
            config.top_k is not None
            or config.top_p is not None
            or config.repetition_penalty != 1.0
            or config.seed is not None
            or not config.is_greedy
        ):
            raise InvalidBenchmarkConfigError("a precision matrix needs greedy decoding")
        self._runner.validate(prompt, config, warmup_runs, measured_runs, label)
        if self._stored_count() >= MAX_MATRICES:
            raise MatrixLimitError("too many matrices")
        if not self._slot.try_acquire():
            raise OverloadedError("a benchmark is already running")
        order = (REFERENCE_PRECISION, *others)
        record = MatrixRecord(
            matrix_id=uuid.uuid4().hex,
            status="queued",
            created_at=self._clock(),
            finished_at=None,
            error_code=None,
            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
            prompt_chars=len(prompt),
            config={
                "max_new_tokens": config.max_new_tokens,
                "warmup_runs": warmup_runs,
                "measured_runs": measured_runs,
                "label": label,
            },
            variants=tuple(
                VariantResult(p, "pending", None, None, None, None, None) for p in order
            ),
        )
        live = _Live(record)
        try:
            with self._lock:
                self._live[record.matrix_id] = live
            self._save(record)
            thread = threading.Thread(
                target=contextvars.copy_context().run,
                args=(self._work, live, prompt, config, warmup_runs, measured_runs, label),
                name="inferx-precision-matrix",
                daemon=True,
            )
            thread.start()
        except BaseException:
            self._slot.release()
            raise
        return record

    def get(self, matrix_id: str) -> MatrixRecord:
        with self._lock:
            live = self._live.get(matrix_id)
        if live is not None:
            return live.record
        try:
            stored = self._matrices.get(matrix_id)
        except PersistenceUnavailableError:
            stored = None
        if stored is None:
            raise MatrixNotFoundError("matrix not found")
        return settled(stored)

    def list(self, limit: int = MAX_MATRICES) -> list[MatrixRecord]:
        try:
            stored = {m.matrix_id: m for m in self._matrices.list(limit)}
        except PersistenceUnavailableError:
            stored = {}
        with self._lock:
            for matrix_id, live in self._live.items():
                stored[matrix_id] = live.record
        merged = sorted(stored.values(), key=lambda m: (m.created_at, m.matrix_id), reverse=True)
        return [settled(m) for m in merged[:limit]]

    def cancel(self, matrix_id: str) -> MatrixRecord:
        with self._lock:
            live = self._live.get(matrix_id)
        if live is None:
            return self.get(matrix_id)  # finished earlier or from another process
        if live.active:
            live.cancel.set()
        return live.record

    def delete(self, matrix_id: str) -> None:
        """Remove a finished matrix. Its benchmark records stay (they have their own delete)."""
        with self._lock:
            live = self._live.get(matrix_id)
            if live is not None and live.active:
                raise MatrixRunningError("cancel the matrix before deleting it")
        # Its last save must not bring it back: refuse while that is still being written.
        if live is not None and not live.done.wait(self._delete_wait_s):
            raise MatrixRunningError("the matrix is still being saved; try again")
        found = self._matrices.delete(matrix_id)
        with self._lock:
            found = self._live.pop(matrix_id, None) is not None or found
        if not found:
            raise MatrixNotFoundError("matrix not found")

    def cancel_all(self) -> None:
        with self._lock:
            for live in self._live.values():
                if live.active:
                    live.cancel.set()

    def wait_idle(self, timeout_s: float) -> bool:
        with self._lock:
            active = [live for live in self._live.values() if live.active]
        deadline = threading.Event()
        timer = threading.Timer(timeout_s, deadline.set)
        timer.start()
        try:
            for live in active:
                while not live.done.is_set() and not deadline.is_set():
                    live.done.wait(0.02)
        finally:
            timer.cancel()
        return all(live.done.is_set() for live in active)

    def recover_interrupted(self) -> int:
        """Mark matrices a previous process left queued or running as failed / interrupted."""
        try:
            return self._matrices.mark_interrupted(self._clock())
        except PersistenceUnavailableError:
            return 0

    # --- the background thread ------------------------------------------------------------

    def _work(
        self,
        live: _Live,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
    ) -> None:
        final: MatrixStatus = "failed"
        error_code: str | None = None
        reference_ids: tuple[int, ...] | None = None
        try:
            self._update(live, status="running")
            with self._runner.hold(live.cancel):
                for index, variant in enumerate(live.record.variants):
                    if live.cancel.is_set():
                        final = "cancelled"
                        self._skip_from(live, index)
                        break
                    self._set_variant(live, index, replace(variant, status="running"))
                    captured: list[tuple[tuple[int, ...], bool]] = []
                    result, stop = self._run_variant(
                        live, variant.precision, prompt, config, warmup_runs, measured_runs, label,
                        captured,
                    )  # fmt: skip
                    if variant.precision == REFERENCE_PRECISION:
                        if result.status != "completed":
                            error_code = result.error_code
                            final = "cancelled" if result.status == "cancelled" else "failed"
                            self._set_variant(live, index, result)
                            self._skip_from(live, index + 1)
                            break
                        reference_ids = captured[-1][0] if captured else None
                    elif result.status == "completed" and captured:
                        ids, same = captured[-1]
                        agreement = (
                            None if reference_ids is None else compare_outputs(reference_ids, ids)
                        )
                        result = replace(result, agreement=agreement, deterministic=same)
                    if variant.precision == REFERENCE_PRECISION and captured:
                        result = replace(result, deterministic=captured[-1][1])
                    self._set_variant(live, index, result)
                    if stop:
                        final = "cancelled"
                        self._skip_from(live, index + 1)
                        break
                else:
                    final = "completed"
        except RequestCancelledError:  # cancelled while waiting for the model
            final = "cancelled"
            self._skip_pending(live)
        except Exception as exc:  # the matrix itself failed, not a variant
            logger.error("matrix_failed", extra={"error_type": type(exc).__name__})
            error_code = _failure_code(exc)
            final = "failed"
            self._skip_pending(live)
        finally:
            self._slot.release()
            self._update(live, status=final, error_code=error_code, finished_at=self._clock())
            self._metrics.increment("jobs_total", {"kind": "matrix", "status": final})
            live.done.set()

    def _run_variant(
        self,
        live: _Live,
        precision: str,
        prompt: str,
        config: GenerationConfig,
        warmup_runs: int,
        measured_runs: int,
        label: str | None,
        captured: list[tuple[tuple[int, ...], bool]],
    ) -> tuple[VariantResult, bool]:
        """Run one variant. Returns its result and whether the matrix must stop (cancelled)."""
        try:
            record = self._runner.execute(
                prompt, config, warmup_runs, measured_runs, label, live.cancel,
                precision=precision,
                held=True,
                on_output=lambda ids, same: captured.append((ids, same)),
            )  # fmt: skip
        except RequestCancelledError:
            return VariantResult(precision, "cancelled", None, None, None, None, None), True
        except Exception as exc:
            code = _failure_code(exc)
            logger.error("matrix_variant_failed", extra={"error_type": type(exc).__name__})
            return VariantResult(precision, "failed", None, None, code, None, None), False
        dtype = record.environment.get("resolved_dtype")
        status = (
            record.status if record.status in ("completed", "failed", "cancelled") else "failed"
        )
        stop = status == "cancelled"
        return (
            VariantResult(
                precision,
                status,
                dtype,
                record.benchmark_id,
                record.error_code,
                None,
                None,  # type: ignore[arg-type]
            ),
            stop,
        )

    # --- state helpers -----------------------------------------------------------------------

    def _update(self, live: _Live, **changes: object) -> None:
        live.record = replace(live.record, **changes)  # type: ignore[arg-type]
        self._save(live.record)

    def _set_variant(self, live: _Live, index: int, variant: VariantResult) -> None:
        variants = list(live.record.variants)
        variants[index] = variant
        self._update(live, variants=tuple(variants))

    def _skip_from(self, live: _Live, start: int) -> None:
        variants = [
            replace(v, status="skipped") if i >= start and v.status == "pending" else v
            for i, v in enumerate(live.record.variants)
        ]
        self._update(live, variants=tuple(variants))

    def _skip_pending(self, live: _Live) -> None:
        self._skip_from(live, 0)

    def _save(self, record: MatrixRecord) -> None:
        try:
            self._matrices.save(record)
        except PersistenceUnavailableError:
            logger.error("matrix_persist_failed")

    def _stored_count(self) -> int:
        try:
            return self._matrices.count()
        except PersistenceUnavailableError:
            return 0
