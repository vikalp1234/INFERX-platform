from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import BenchmarkJobRow
from app.application.dto.benchmark_job import JobView
from app.domain.exceptions import DuplicateRunError, PersistenceUnavailableError

logger = logging.getLogger(__name__)

_FIELDS = (
    "job_id created_at finished_at status label completed_runs total_runs attempts "
    "benchmark_id error_code"
).split()


def _values(job: JobView) -> dict[str, Any]:
    return {name: getattr(job, name) for name in _FIELDS}


def _view(row: BenchmarkJobRow) -> JobView:
    return JobView(**{name: getattr(row, name) for name in _FIELDS})


class SqlAlchemyBenchmarkJobRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, job: JobView) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(BenchmarkJobRow(**_values(job)))
        except IntegrityError as exc:
            raise DuplicateRunError("benchmark job already exists") from exc
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def update(self, job: JobView) -> None:
        values = _values(job)
        try:
            with self._sessions() as session, session.begin():
                session.execute(
                    update(BenchmarkJobRow)
                    .where(BenchmarkJobRow.job_id == job.job_id)
                    .values(**values)
                )
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, job_id: str) -> JobView | None:
        try:
            with self._sessions() as session:
                row = session.get(BenchmarkJobRow, job_id)
                return None if row is None else _view(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self, limit: int) -> list[JobView]:
        stmt = (
            select(BenchmarkJobRow)
            .order_by(BenchmarkJobRow.created_at.desc(), BenchmarkJobRow.job_id.desc())
            .limit(limit)
        )
        try:
            with self._sessions() as session:
                return [_view(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def mark_interrupted(self, finished_at: datetime) -> int:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    update(BenchmarkJobRow)
                    .where(BenchmarkJobRow.status.in_(("queued", "running")))
                    .values(status="failed", error_code="interrupted", finished_at=finished_at)
                )
                return int(result.rowcount or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("benchmark job store unavailable")
