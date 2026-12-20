import importlib.util

import pytest

from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine

PG = "postgresql+psycopg://user:SECRETPW@dbhost.invalid:5432/inferx"


def test_missing_driver_gives_a_fixed_message_naming_the_extra(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    with pytest.raises(PersistenceUnavailableError) as info:
        build_engine(PG)
    assert "'postgres' extra" in str(info.value)
    assert "SECRETPW" not in str(info.value) and "dbhost" not in str(info.value)


def test_postgres_engine_uses_pre_ping_and_makes_no_connection():
    engine = build_engine(PG)  # lazy: nothing connects here
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def test_postgres_url_variants_are_accepted_by_the_engine_builder():
    for url in ("postgres://u@h/d", "postgresql://u@h/d"):
        engine = build_engine(url)
        assert engine.dialect.driver == "psycopg"
        engine.dispose()


def test_unsupported_scheme_stops_the_engine_builder_without_echoing_the_url():
    with pytest.raises(ValueError) as info:
        build_engine("mysql://user:SECRETPW@dbhost/db")
    assert "SECRETPW" not in str(info.value)


def test_sqlite_engine_is_unchanged(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'a.db'}")
    try:
        with engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert engine.dialect.name == "sqlite"
    finally:
        engine.dispose()
