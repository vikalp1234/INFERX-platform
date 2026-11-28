import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import InferenceRunRow
from app.domain.exceptions import DuplicateRunError, PersistenceUnavailableError
from app.domain.inference.run_record import InferenceRunRecord

logger = logging.getLogger(__name__)

_FIELDS = (
    "request_id created_at kind model_id revision status finish_reason error_code "
    "prompt_tokens output_tokens ttft_ms tpot_ms decode_tps total_ms source"
).split()


def _to_row(record: InferenceRunRecord) -> InferenceRunRow:
    values: dict[str, Any] = {name: getattr(record, name) for name in _FIELDS}
    return InferenceRunRow(
        **values,
        config=dict(record.config),
        token_offsets_ns=list(record.token_offsets_ns),
        environment=dict(record.environment),
    )


def _to_record(row: InferenceRunRow) -> InferenceRunRecord:
    values: dict[str, Any] = {name: getattr(row, name) for name in _FIELDS}
    return InferenceRunRecord(
        **values,
        config=dict(row.config),
        token_offsets_ns=tuple(row.token_offsets_ns),
        environment=dict(row.environment),
    )


class SqlAlchemyRunRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, record: InferenceRunRecord) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(_to_row(record))
        except IntegrityError as exc:
            raise DuplicateRunError("run already exists") from exc
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, request_id: str) -> InferenceRunRecord | None:
        try:
            with self._sessions() as session:
                row = session.get(InferenceRunRow, request_id)
                return None if row is None else _to_record(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self, limit: int, offset: int, status: str | None) -> list[InferenceRunRecord]:
        stmt = select(InferenceRunRow)
        if status is not None:
            stmt = stmt.where(InferenceRunRow.status == status)
        stmt = (
            stmt.order_by(InferenceRunRow.created_at.desc(), InferenceRunRow.request_id.asc())
            .limit(limit)
            .offset(offset)
        )
        try:
            with self._sessions() as session:
                return [_to_record(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count(self, status: str | None) -> int:
        stmt = select(func.count()).select_from(InferenceRunRow)
        if status is not None:
            stmt = stmt.where(InferenceRunRow.status == status)
        try:
            with self._sessions() as session:
                return int(session.scalar(stmt) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete(self, request_id: str) -> bool:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    delete(InferenceRunRow).where(InferenceRunRow.request_id == request_id)
                )
                return bool(result.rowcount)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("run store unavailable")
