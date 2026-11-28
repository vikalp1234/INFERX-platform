"""Run Alembic migrations programmatically."""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.exc import SQLAlchemyError

from app.domain.exceptions import PersistenceUnavailableError

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parents[3]


def upgrade_to_head(url: str) -> None:
    from app.infrastructure.database.engine import build_engine

    config = Config()
    config.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
    config.attributes["url"] = url
    try:
        build_engine(url).dispose()  # creates the SQLite directory and checks the file opens
        command.upgrade(config, "head")
    except (SQLAlchemyError, OSError) as exc:
        logger.error("migration_failed", extra={"error_type": type(exc).__name__})
        raise PersistenceUnavailableError("database could not be migrated") from exc
