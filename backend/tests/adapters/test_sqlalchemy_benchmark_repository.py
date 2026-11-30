import pytest

from app.adapters.outbound.persistence.sqlalchemy_benchmark_repository import (
    SqlAlchemyBenchmarkRepository,
)
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.benchmark_repository_contract import (
    BenchmarkRepositoryContract,
    make_benchmark,
)


class TestSqlAlchemyBenchmarkRepository(BenchmarkRepositoryContract):
    def make_repo(self, tmp_path):
        url = f"sqlite:///{tmp_path / 'inferx.db'}"
        upgrade_to_head(url)
        return SqlAlchemyBenchmarkRepository(build_session_factory(build_engine(url)))


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = f"sqlite:///{tmp_path / 'raw.db'}"
    repo = SqlAlchemyBenchmarkRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.add(make_benchmark())
    assert str(tmp_path) not in str(info.value)
