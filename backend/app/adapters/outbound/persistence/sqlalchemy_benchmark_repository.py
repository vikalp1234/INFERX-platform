from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import BenchmarkRunRow
from app.domain.benchmarks.benchmark import BenchmarkObservation, BenchmarkRecord
from app.domain.benchmarks.resources import ResourceSummary
from app.domain.exceptions import DuplicateRunError, PersistenceUnavailableError

logger = logging.getLogger(__name__)

_FIELDS = (
    "benchmark_id created_at label status error_code model_id revision prompt_tokens "
    "warmup_runs measured_runs source protocol_version prompt_sha256 prompt_chars "
    "experiment_id experiment_run_id point_index point_label kv_cache_estimate_bytes"
).split()


def _observation_to_json(o: BenchmarkObservation) -> dict[str, Any]:
    return {
        "index": o.index,
        "output_tokens": o.output_tokens,
        "ttft_ms": o.ttft_ms,
        "tpot_ms": o.tpot_ms,
        "decode_tps": o.decode_tps,
        "total_ms": o.total_ms,
        "token_offsets_ns": list(o.token_offsets_ns),
    }


def _observation_from_json(data: dict[str, Any]) -> BenchmarkObservation:
    return BenchmarkObservation(**{**data, "token_offsets_ns": tuple(data["token_offsets_ns"])})


def _to_row(record: BenchmarkRecord) -> BenchmarkRunRow:
    values: dict[str, Any] = {name: getattr(record, name) for name in _FIELDS}
    return BenchmarkRunRow(
        **values,
        config=dict(record.config),
        observations=[_observation_to_json(o) for o in record.observations],
        environment=dict(record.environment),
        limitations=list(record.limitations),
        resources=None if record.resources is None else dataclasses.asdict(record.resources),
    )


def _to_record(row: BenchmarkRunRow) -> BenchmarkRecord:
    values: dict[str, Any] = {name: getattr(row, name) for name in _FIELDS}
    return BenchmarkRecord(
        **values,
        config=dict(row.config),
        observations=tuple(_observation_from_json(o) for o in row.observations),
        environment=dict(row.environment),
        limitations=tuple(row.limitations),
        resources=None if row.resources is None else ResourceSummary(**row.resources),
    )


class SqlAlchemyBenchmarkRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, record: BenchmarkRecord) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(_to_row(record))
        except IntegrityError as exc:
            raise DuplicateRunError("benchmark already exists") from exc
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, benchmark_id: str) -> BenchmarkRecord | None:
        try:
            with self._sessions() as session:
                row = session.get(BenchmarkRunRow, benchmark_id)
                return None if row is None else _to_record(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self, limit: int, offset: int) -> list[BenchmarkRecord]:
        stmt = (
            select(BenchmarkRunRow)
            .order_by(BenchmarkRunRow.created_at.desc(), BenchmarkRunRow.benchmark_id.asc())
            .limit(limit)
            .offset(offset)
        )
        try:
            with self._sessions() as session:
                return [_to_record(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list_for_run(self, experiment_run_id: str) -> list[BenchmarkRecord]:
        stmt = (
            select(BenchmarkRunRow)
            .where(BenchmarkRunRow.experiment_run_id == experiment_run_id)
            .order_by(BenchmarkRunRow.point_index.asc(), BenchmarkRunRow.benchmark_id.asc())
        )
        try:
            with self._sessions() as session:
                return [_to_record(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete_for_experiment(self, experiment_id: str) -> int:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    delete(BenchmarkRunRow).where(BenchmarkRunRow.experiment_id == experiment_id)
                )
                return int(result.rowcount or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count(self) -> int:
        try:
            with self._sessions() as session:
                return int(session.scalar(select(func.count()).select_from(BenchmarkRunRow)) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def delete(self, benchmark_id: str) -> bool:
        try:
            with self._sessions() as session, session.begin():
                result = session.execute(
                    delete(BenchmarkRunRow).where(BenchmarkRunRow.benchmark_id == benchmark_id)
                )
                return bool(result.rowcount)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("benchmark store unavailable")
