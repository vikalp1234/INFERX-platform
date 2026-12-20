import importlib.util
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.url import normalize_database_url


def build_engine(url: str) -> Engine:
    """Create an engine.

    SQLite: create the parent directory, WAL mode, foreign keys on. PostgreSQL: psycopg 3 with
    ``pool_pre_ping`` so a restarted database is noticed. The URL is never put in an error.
    """
    url = normalize_database_url(url)
    parsed = make_url(url)
    is_sqlite = parsed.get_backend_name() == "sqlite"
    if not is_sqlite and importlib.util.find_spec("psycopg") is None:
        raise PersistenceUnavailableError(
            "PostgreSQL driver is not installed; install the 'postgres' extra"
        )
    if is_sqlite and parsed.database and parsed.database != ":memory:":
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    if is_sqlite:
        engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_connection, _record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine
    return create_engine(url, pool_pre_ping=True, future=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
