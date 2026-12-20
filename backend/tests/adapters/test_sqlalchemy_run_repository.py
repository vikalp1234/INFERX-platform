import pytest
from sqlalchemy import text

from app.adapters.outbound.persistence.sqlalchemy_run_repository import SqlAlchemyRunRepository
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.run_repository_contract import RunRepositoryContract, make_record
from tests.database import database_url, sqlite_only


def sqlite_url(tmp_path, name="inferx.db"):
    return database_url(tmp_path, name)


class TestSqlAlchemyRunRepository(RunRepositoryContract):
    def make_repo(self, tmp_path):
        url = sqlite_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyRunRepository(build_session_factory(build_engine(url)))


@sqlite_only
def test_pragmas_are_applied_on_new_connections(tmp_path):
    engine = build_engine(sqlite_url(tmp_path))
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA journal_mode")).scalar().lower() == "wal"


def test_repository_does_not_create_tables_itself(tmp_path):
    url = sqlite_url(tmp_path)  # no migration run
    repo = SqlAlchemyRunRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError):
        repo.add(make_record())


def test_database_errors_do_not_leak_details(tmp_path):
    url = sqlite_url(tmp_path)
    repo = SqlAlchemyRunRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.get("x")
    assert str(tmp_path) not in str(info.value)
