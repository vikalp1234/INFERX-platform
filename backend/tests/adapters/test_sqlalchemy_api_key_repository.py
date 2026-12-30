import pytest

from app.adapters.outbound.persistence.sqlalchemy_api_key_repository import (
    SqlAlchemyApiKeyRepository,
)
from app.adapters.outbound.persistence.tables import Base
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.api_key_repository_contract import ApiKeyRepositoryContract, api_key
from tests.database import database_url
from tests.fakes.in_memory_api_key_repository import InMemoryApiKeyRepository


class TestSqlAlchemyApiKeyRepository(ApiKeyRepositoryContract):
    def make_repo(self, tmp_path):
        url = database_url(tmp_path)
        upgrade_to_head(url)
        return SqlAlchemyApiKeyRepository(build_session_factory(build_engine(url)))


class TestInMemoryApiKeyRepository(ApiKeyRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryApiKeyRepository()


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = database_url(tmp_path, "raw.db")
    repo = SqlAlchemyApiKeyRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.add(api_key())
    assert str(tmp_path) not in str(info.value)


def test_table_has_no_column_for_the_key():
    columns = {c.name for c in Base.metadata.tables["api_keys"].columns}
    assert columns == {"key_id", "name", "digest", "created_at", "expires_at", "revoked_at"}
