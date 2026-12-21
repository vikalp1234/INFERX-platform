from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import BenchmarkBaselineRow
from app.application.dto.baseline import Baseline
from app.domain.exceptions import PersistenceUnavailableError

logger = logging.getLogger(__name__)


def _view(row: BenchmarkBaselineRow) -> Baseline:
    return Baseline(name=row.name, benchmark_id=row.benchmark_id, created_at=row.created_at)


class SqlAlchemyBaselineRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def put(self, baseline: Baseline) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.merge(
                    BenchmarkBaselineRow(
                        name=baseline.name,
                        benchmark_id=baseline.benchmark_id,
                        created_at=baseline.created_at,
                    )
                )
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, name: str) -> Baseline | None:
        try:
            with self._sessions() as session:
                row = session.get(BenchmarkBaselineRow, name)
                return None if row is None else _view(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self) -> list[Baseline]:
        stmt = select(BenchmarkBaselineRow).order_by(
            BenchmarkBaselineRow.created_at.desc(), BenchmarkBaselineRow.name.asc()
        )
        try:
            with self._sessions() as session:
                return [_view(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete(self, name: str) -> bool:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    delete(BenchmarkBaselineRow).where(BenchmarkBaselineRow.name == name)
                )
                return bool(result.rowcount)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count(self) -> int:
        try:
            with self._sessions() as session:
                return int(session.scalar(select(func.count(BenchmarkBaselineRow.name))) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("baseline store unavailable")
