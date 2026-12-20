import pytest

from app.adapters.outbound.persistence.sqlalchemy_benchmark_job_repository import (
    SqlAlchemyBenchmarkJobRepository,
)
from app.adapters.outbound.persistence.tables import Base
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.benchmark_job_repository_contract import BenchmarkJobRepositoryContract, job
from tests.database import database_url
from tests.fakes.in_memory_benchmark_job_repository import InMemoryBenchmarkJobRepository


class TestSqlAlchemyBenchmarkJobRepository(BenchmarkJobRepositoryContract):
    def make_repo(self, tmp_path):
        url = database_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyBenchmarkJobRepository(build_session_factory(build_engine(url)))


class TestInMemoryBenchmarkJobRepository(BenchmarkJobRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryBenchmarkJobRepository()


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = database_url(tmp_path, "raw.db")
    repo = SqlAlchemyBenchmarkJobRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.add(job())
    assert str(tmp_path) not in str(info.value)


def test_table_has_no_prompt_column():
    columns = {c.name for c in Base.metadata.tables["benchmark_jobs"].columns}
    assert columns == {
        "job_id",
        "created_at",
        "finished_at",
        "status",
        "label",
        "completed_runs",
        "total_runs",
        "attempts",
        "benchmark_id",
        "error_code",
    }
