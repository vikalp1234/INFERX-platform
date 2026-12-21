import pytest

from app.adapters.outbound.persistence.sqlalchemy_baseline_repository import (
    SqlAlchemyBaselineRepository,
)
from app.adapters.outbound.persistence.tables import Base
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.baseline_repository_contract import BaselineRepositoryContract, baseline
from tests.database import database_url
from tests.fakes.in_memory_baseline_repository import InMemoryBaselineRepository


class TestSqlAlchemyBaselineRepository(BaselineRepositoryContract):
    def make_repo(self, tmp_path):
        url = database_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyBaselineRepository(build_session_factory(build_engine(url)))


class TestInMemoryBaselineRepository(BaselineRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryBaselineRepository()


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = database_url(tmp_path, "raw.db")
    repo = SqlAlchemyBaselineRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.put(baseline())
    assert str(tmp_path) not in str(info.value)


def test_the_in_memory_repository_can_simulate_an_outage():
    with pytest.raises(PersistenceUnavailableError):
        InMemoryBaselineRepository(fail=True).list()


def test_table_holds_only_a_name_a_record_id_and_a_time():
    columns = {c.name for c in Base.metadata.tables["benchmark_baselines"].columns}
    assert columns == {"name", "benchmark_id", "created_at"}
