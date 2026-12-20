import logging
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, text

from app.adapters.outbound.persistence.sqlalchemy_benchmark_job_repository import (
    SqlAlchemyBenchmarkJobRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_run_repository import SqlAlchemyRunRepository
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.benchmark_job_repository_contract import job
from tests.contract.run_repository_contract import make_record
from tests.database import POSTGRES_URL, database_url, requires_postgres


@requires_postgres
@pytest.mark.parametrize("zone", ["Asia/Kolkata", "America/New_York", "UTC"])
def test_timestamps_round_trip_under_non_utc_session_timezones(tmp_path, zone):
    url = database_url(tmp_path)
    upgrade_to_head(url)
    engine = create_engine(url, connect_args={"options": f"-c timezone={zone}"})
    sessions = build_session_factory(engine)
    jobs, runs = SqlAlchemyBenchmarkJobRepository(sessions), SqlAlchemyRunRepository(sessions)
    written = job("tz", "completed", finished_at=datetime(2026, 7, 1, 12, 0, tzinfo=UTC))
    jobs.add(written)
    record = make_record()
    runs.add(record)
    with engine.connect() as conn:
        assert conn.execute(text("SHOW timezone")).scalar() == zone  # the session is not UTC
    assert jobs.get("tz") == written
    assert runs.get(record.request_id).created_at == record.created_at
    engine.dispose()


def test_unreachable_database_leaks_neither_url_nor_password(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    url = "postgresql+psycopg://someone:SECRETPW@127.0.0.1:1/inferx"
    repo = SqlAlchemyBenchmarkJobRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as error:
        repo.add(job())
    with pytest.raises(PersistenceUnavailableError) as migration:
        upgrade_to_head(url)
    seen = f"{error.value!r} {migration.value!r} {caplog.text}"
    assert "SECRETPW" not in seen and "127.0.0.1" not in seen and "someone" not in seen


@requires_postgres
def test_a_dropped_connection_is_recovered_by_pre_ping(tmp_path):
    url = database_url(tmp_path)
    upgrade_to_head(url)
    engine = build_engine(url)
    repo = SqlAlchemyBenchmarkJobRepository(build_session_factory(engine))
    repo.add(job("a"))
    with create_engine(POSTGRES_URL).connect() as other:  # kill every other connection
        other.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        )
        other.commit()
    assert repo.get("a") is not None  # the pool noticed the dead connection and reconnected
    engine.dispose()
