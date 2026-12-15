from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import EvaluationRunRow
from app.domain.evaluation.dataset import DatasetProvenance
from app.domain.evaluation.record import EvaluationRecord, ItemResult
from app.domain.exceptions import DuplicateRunError, PersistenceUnavailableError

logger = logging.getLogger(__name__)

_FIELDS = (
    "evaluation_id created_at label status error_code model_id revision evaluator_name "
    "evaluator_version protocol_version"
).split()


def _to_row(record: EvaluationRecord) -> EvaluationRunRow:
    values: dict[str, Any] = {name: getattr(record, name) for name in _FIELDS}
    d = record.dataset
    return EvaluationRunRow(
        **values,
        dataset_name=d.name,
        dataset_source=d.source,
        dataset_licence=d.licence,
        dataset_sha256=d.sha256,
        dataset_item_count=d.item_count,
        config=dict(record.config),
        items=[dataclasses.asdict(i) for i in record.items],
        environment=dict(record.environment),
        limitations=list(record.limitations),
    )


def _to_record(row: EvaluationRunRow) -> EvaluationRecord:
    values: dict[str, Any] = {name: getattr(row, name) for name in _FIELDS}
    return EvaluationRecord(
        **values,
        dataset=DatasetProvenance(
            row.dataset_name,
            row.dataset_source,
            row.dataset_licence,
            row.dataset_sha256,
            row.dataset_item_count,
        ),
        config=dict(row.config),
        items=tuple(ItemResult(**i) for i in row.items),
        environment=dict(row.environment),
        limitations=tuple(row.limitations),
    )


class SqlAlchemyEvaluationRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, record: EvaluationRecord) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(_to_row(record))
        except IntegrityError as exc:
            raise DuplicateRunError("evaluation already exists") from exc
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, evaluation_id: str) -> EvaluationRecord | None:
        try:
            with self._sessions() as session:
                row = session.get(EvaluationRunRow, evaluation_id)
                return None if row is None else _to_record(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self, limit: int, offset: int) -> list[EvaluationRecord]:
        stmt = (
            select(EvaluationRunRow)
            .order_by(EvaluationRunRow.created_at.desc(), EvaluationRunRow.evaluation_id.asc())
            .limit(limit)
            .offset(offset)
        )
        try:
            with self._sessions() as session:
                return [_to_record(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count(self) -> int:
        try:
            with self._sessions() as session:
                return int(session.scalar(select(func.count()).select_from(EvaluationRunRow)) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("evaluation store unavailable")
