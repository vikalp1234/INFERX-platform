from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import ExperimentRow, ExperimentRunRow
from app.domain.exceptions import (
    DuplicateRunError,
    ExperimentRunNotFoundError,
    PersistenceUnavailableError,
)
from app.domain.experiments.experiment import Experiment, ExperimentRun

logger = logging.getLogger(__name__)

_EXPERIMENT_FIELDS = (
    "experiment_id name question kind created_at warmup_runs measured_runs prompt_sha256 "
    "prompt_chars sweep_filler sweep_filler_version"
).split()
_RUN_FIELDS = (
    "run_id experiment_id created_at finished_at status error_code points_planned points_done"
).split()


def _experiment_row(e: Experiment) -> ExperimentRow:
    values: dict[str, Any] = {name: getattr(e, name) for name in _EXPERIMENT_FIELDS}
    return ExperimentRow(
        **values,
        config=dict(e.config),
        sweep_targets=None if e.sweep_targets is None else list(e.sweep_targets),
    )


def _experiment(row: ExperimentRow) -> Experiment:
    values: dict[str, Any] = {name: getattr(row, name) for name in _EXPERIMENT_FIELDS}
    return Experiment(
        **values,
        config=dict(row.config),
        sweep_targets=None if row.sweep_targets is None else tuple(row.sweep_targets),
    )


def _run(row: ExperimentRunRow) -> ExperimentRun:
    values: dict[str, Any] = {name: getattr(row, name) for name in _RUN_FIELDS}
    return ExperimentRun(**values)


class SqlAlchemyExperimentRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, experiment: Experiment) -> None:
        self._insert(_experiment_row(experiment), "experiment already exists")

    def get(self, experiment_id: str) -> Experiment | None:
        row = self._get(ExperimentRow, experiment_id)
        return None if row is None else _experiment(row)

    def list(self, limit: int, offset: int) -> list[Experiment]:
        stmt = (
            select(ExperimentRow)
            .order_by(ExperimentRow.created_at.desc(), ExperimentRow.experiment_id.asc())
            .limit(limit)
            .offset(offset)
        )
        return self._all(stmt, _experiment)

    def count(self) -> int:
        try:
            with self._sessions() as session:
                return int(session.scalar(select(func.count()).select_from(ExperimentRow)) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete(self, experiment_id: str) -> bool:
        try:
            with self._sessions() as session, session.begin():
                session.execute(
                    delete(ExperimentRunRow).where(ExperimentRunRow.experiment_id == experiment_id)
                )
                result = session.execute(
                    delete(ExperimentRow).where(ExperimentRow.experiment_id == experiment_id)
                )
                return bool(result.rowcount)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def add_run(self, run: ExperimentRun) -> None:
        values: dict[str, Any] = {name: getattr(run, name) for name in _RUN_FIELDS}
        self._insert(ExperimentRunRow(**values), "experiment run already exists")

    def update_run(self, run: ExperimentRun) -> None:
        values: dict[str, Any] = {name: getattr(run, name) for name in _RUN_FIELDS}
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    update(ExperimentRunRow)
                    .where(ExperimentRunRow.run_id == run.run_id)
                    .values(**values)
                )
                if not result.rowcount:
                    raise ExperimentRunNotFoundError("experiment run not found")
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get_run(self, run_id: str) -> ExperimentRun | None:
        row = self._get(ExperimentRunRow, run_id)
        return None if row is None else _run(row)

    def list_runs(self, experiment_id: str) -> list[ExperimentRun]:
        stmt = (
            select(ExperimentRunRow)
            .where(ExperimentRunRow.experiment_id == experiment_id)
            .order_by(ExperimentRunRow.created_at.desc(), ExperimentRunRow.run_id.asc())
        )
        return self._all(stmt, _run)

    def mark_interrupted(self, finished_at: datetime) -> int:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    update(ExperimentRunRow)
                    .where(ExperimentRunRow.status == "running")
                    .values(status="failed", error_code="interrupted", finished_at=finished_at)
                )
                return int(result.rowcount or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def _insert(self, row: ExperimentRow | ExperimentRunRow, duplicate_message: str) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(row)
        except IntegrityError as exc:
            raise DuplicateRunError(duplicate_message) from exc
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def _get(self, model: type[Any], key: str) -> Any:
        try:
            with self._sessions() as session:
                row = session.get(model, key)
                if row is not None:
                    session.expunge(row)
                return row
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def _all(self, stmt: Any, convert: Callable[[Any], Any]) -> list[Any]:
        try:
            with self._sessions() as session:
                return cast(list[Any], [convert(row) for row in session.scalars(stmt)])
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("experiment store unavailable")
