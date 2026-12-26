from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import BenchmarkMatrixRow
from app.application.dto.matrix import MatrixRecord, VariantResult
from app.domain.benchmarks.agreement import OutputAgreement
from app.domain.exceptions import PersistenceUnavailableError

logger = logging.getLogger(__name__)


def _variant_to_json(v: VariantResult) -> dict[str, Any]:
    return {
        "precision": v.precision,
        "status": v.status,
        "resolved_dtype": v.resolved_dtype,
        "benchmark_id": v.benchmark_id,
        "error_code": v.error_code,
        "deterministic": v.deterministic,
        "agreement": None
        if v.agreement is None
        else {
            "exact_match": v.agreement.exact_match,
            "common_prefix_tokens": v.agreement.common_prefix_tokens,
            "output_tokens": v.agreement.output_tokens,
            "reference_tokens": v.agreement.reference_tokens,
            "position_agreement": v.agreement.position_agreement,
        },
    }


def _variant_from_json(data: dict[str, Any]) -> VariantResult:
    agreement = data.get("agreement")
    return VariantResult(
        precision=data["precision"],
        status=data["status"],
        resolved_dtype=data.get("resolved_dtype"),
        benchmark_id=data.get("benchmark_id"),
        error_code=data.get("error_code"),
        agreement=None if agreement is None else OutputAgreement(**agreement),
        deterministic=data.get("deterministic"),
    )


def _values(record: MatrixRecord) -> dict[str, Any]:
    return {
        "matrix_id": record.matrix_id,
        "status": record.status,
        "created_at": record.created_at,
        "finished_at": record.finished_at,
        "error_code": record.error_code,
        "prompt_sha256": record.prompt_sha256,
        "prompt_chars": record.prompt_chars,
        "config": dict(record.config),
        "variants": [_variant_to_json(v) for v in record.variants],
    }


def _record(row: BenchmarkMatrixRow) -> MatrixRecord:
    return MatrixRecord(
        matrix_id=row.matrix_id,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        finished_at=row.finished_at,
        error_code=row.error_code,
        prompt_sha256=row.prompt_sha256,
        prompt_chars=row.prompt_chars,
        config=dict(row.config),
        variants=tuple(_variant_from_json(v) for v in row.variants),
    )


class SqlAlchemyMatrixRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def save(self, record: MatrixRecord) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.merge(BenchmarkMatrixRow(**_values(record)))
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, matrix_id: str) -> MatrixRecord | None:
        try:
            with self._sessions() as session:
                row = session.get(BenchmarkMatrixRow, matrix_id)
                return None if row is None else _record(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self, limit: int) -> list[MatrixRecord]:
        stmt = (
            select(BenchmarkMatrixRow)
            .order_by(BenchmarkMatrixRow.created_at.desc(), BenchmarkMatrixRow.matrix_id.desc())
            .limit(limit)
        )
        try:
            with self._sessions() as session:
                return [_record(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count(self) -> int:
        try:
            with self._sessions() as session:
                return int(session.scalar(select(func.count(BenchmarkMatrixRow.matrix_id))) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete(self, matrix_id: str) -> bool:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    delete(BenchmarkMatrixRow).where(BenchmarkMatrixRow.matrix_id == matrix_id)
                )
                return bool(result.rowcount)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def mark_interrupted(self, finished_at: datetime) -> int:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    update(BenchmarkMatrixRow)
                    .where(BenchmarkMatrixRow.status.in_(("queued", "running")))
                    .values(status="failed", error_code="interrupted", finished_at=finished_at)
                )
                return int(result.rowcount or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("matrix store unavailable")
