"""One place that decides which database the persistence tests run on.

By default every test gets a fresh SQLite file. When ``INFERX_TEST_DATABASE_URL`` is set to a
PostgreSQL URL, ``database_url`` empties that database's ``public`` schema and returns the URL,
so the same tests run on PostgreSQL. The URL is a test database: never point it at real data.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

POSTGRES_URL = os.environ.get("INFERX_TEST_DATABASE_URL") or None


def is_postgres() -> bool:
    return POSTGRES_URL is not None


requires_postgres = pytest.mark.skipif(
    not is_postgres(), reason="set INFERX_TEST_DATABASE_URL to a PostgreSQL test database"
)
sqlite_only = pytest.mark.skipif(is_postgres(), reason="SQLite-specific behaviour")


def reset_postgres_schema(url: str) -> None:
    # This drops everything in the database, so refuse one that is not named as a test database.
    name = (make_url(url).database or "").lower()
    if "test" not in name and "scratch" not in name:
        raise RuntimeError("refusing to reset a database whose name does not contain 'test'")
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()


def database_url(tmp_path, name: str = "inferx.db") -> str:
    if POSTGRES_URL is None:
        return f"sqlite:///{tmp_path / name}"
    reset_postgres_schema(POSTGRES_URL)
    return POSTGRES_URL
