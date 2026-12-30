from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.outbound.persistence.tables import ApiKeyRow
from app.domain.access.api_key import ApiKey
from app.domain.exceptions import PersistenceUnavailableError

logger = logging.getLogger(__name__)


def _view(row: ApiKeyRow) -> ApiKey:
    return ApiKey(
        key_id=row.key_id,
        name=row.name,
        digest=row.digest,
        created_at=row.created_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
    )


class SqlAlchemyApiKeyRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sessions = session_factory

    def add(self, key: ApiKey) -> None:
        try:
            with self._sessions() as session, session.begin():
                session.add(
                    ApiKeyRow(
                        key_id=key.key_id,
                        name=key.name,
                        digest=key.digest,
                        created_at=key.created_at,
                        expires_at=key.expires_at,
                        revoked_at=key.revoked_at,
                    )
                )
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def get(self, key_id: str) -> ApiKey | None:
        try:
            with self._sessions() as session:
                row = session.get(ApiKeyRow, key_id)
                return None if row is None else _view(row)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def list(self) -> list[ApiKey]:
        stmt = select(ApiKeyRow).order_by(ApiKeyRow.created_at.desc(), ApiKeyRow.key_id.asc())
        try:
            with self._sessions() as session:
                return [_view(row) for row in session.scalars(stmt)]
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def revoke(self, key_id: str, at: datetime) -> bool:
        stmt = (
            update(ApiKeyRow)
            .where(ApiKeyRow.key_id == key_id, ApiKeyRow.revoked_at.is_(None))
            .values(revoked_at=at)
        )
        try:
            with self._sessions() as session, session.begin():
                session.execute(stmt)
                return session.get(ApiKeyRow, key_id) is not None
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    def count_active(self, now: datetime) -> int:
        stmt = select(func.count(ApiKeyRow.key_id)).where(
            ApiKeyRow.revoked_at.is_(None),
            or_(ApiKeyRow.expires_at.is_(None), ApiKeyRow.expires_at > now),
        )
        try:
            with self._sessions() as session:
                return int(session.scalar(stmt) or 0)
        except SQLAlchemyError as exc:
            raise self._unavailable(exc) from exc

    @staticmethod
    def _unavailable(exc: Exception) -> PersistenceUnavailableError:
        logger.error("persistence_error", extra={"error_type": type(exc).__name__})
        return PersistenceUnavailableError("key store unavailable")
