import pytest

from app.adapters.outbound.persistence.sqlalchemy_experiment_repository import (
    SqlAlchemyExperimentRepository,
)
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.experiment_repository_contract import (
    ExperimentRepositoryContract,
    make_repeat,
)
from tests.database import database_url
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository


class TestSqlAlchemyExperimentRepository(ExperimentRepositoryContract):
    def make_repo(self, tmp_path):
        url = database_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyExperimentRepository(build_session_factory(build_engine(url)))


class TestInMemoryExperimentRepository(ExperimentRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryExperimentRepository()


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = database_url(tmp_path, "raw.db")
    repo = SqlAlchemyExperimentRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.add(make_repeat())
    assert str(tmp_path) not in str(info.value)
