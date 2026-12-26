import pytest
from sqlalchemy import inspect

from app.adapters.outbound.persistence.sqlalchemy_matrix_repository import (
    SqlAlchemyMatrixRepository,
)
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.matrix_repository_contract import MatrixRepositoryContract, matrix
from tests.database import database_url
from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository


class TestSqlAlchemyMatrixRepository(MatrixRepositoryContract):
    def make_repo(self, tmp_path):
        url = database_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyMatrixRepository(build_session_factory(build_engine(url)))


class TestInMemoryMatrixRepository(MatrixRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryMatrixRepository()


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = database_url(tmp_path, "raw.db")
    repo = SqlAlchemyMatrixRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.save(matrix())
    assert str(tmp_path) not in str(info.value)


def test_the_in_memory_repository_can_simulate_an_outage():
    with pytest.raises(PersistenceUnavailableError):
        InMemoryMatrixRepository(fail=True).list(5)


def test_table_columns_cannot_hold_prompt_or_output_text(tmp_path):
    url = database_url(tmp_path)
    upgrade_to_head(url)
    columns = {c["name"] for c in inspect(build_engine(url)).get_columns("benchmark_matrices")}
    assert columns == {
        "matrix_id", "status", "created_at", "finished_at", "error_code", "prompt_sha256",
        "prompt_chars", "config", "variants",
    }  # fmt: skip
