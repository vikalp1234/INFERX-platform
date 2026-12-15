import sqlite3

import pytest

from app.adapters.outbound.persistence.sqlalchemy_evaluation_repository import (
    SqlAlchemyEvaluationRepository,
)
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from tests.contract.evaluation_repository_contract import (
    EvaluationRepositoryContract,
    make_evaluation,
)

EXPECTED_COLUMNS = {
    "evaluation_id", "created_at", "label", "status", "error_code", "model_id", "revision",
    "evaluator_name", "evaluator_version", "dataset_name", "dataset_source", "dataset_licence",
    "dataset_sha256", "dataset_item_count", "config", "items", "environment", "limitations",
    "protocol_version",
}  # fmt: skip


class TestSqlAlchemyEvaluationRepository(EvaluationRepositoryContract):
    def make_repo(self, tmp_path):
        url = f"sqlite:///{tmp_path / 'inferx.db'}"
        upgrade_to_head(url)
        return SqlAlchemyEvaluationRepository(build_session_factory(build_engine(url)))


def test_unmigrated_database_maps_to_persistence_unavailable_without_leaking(tmp_path):
    url = f"sqlite:///{tmp_path / 'raw.db'}"
    repo = SqlAlchemyEvaluationRepository(build_session_factory(build_engine(url)))
    with pytest.raises(PersistenceUnavailableError) as info:
        repo.add(make_evaluation())
    assert str(tmp_path) not in str(info.value)


def test_migration_creates_only_the_documented_columns(tmp_path):
    path = tmp_path / "inferx.db"
    upgrade_to_head(f"sqlite:///{path}")
    with sqlite3.connect(path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(evaluation_runs)")}
    # A text column added later (a prompt, a reference or an output) fails this test.
    assert columns == EXPECTED_COLUMNS


def test_migration_from_0005_keeps_benchmark_rows(tmp_path):
    from alembic import command
    from alembic.config import Config

    from app.infrastructure.database.migrate import _BACKEND_DIR

    path = tmp_path / "inferx.db"
    url = f"sqlite:///{path}"
    config = Config()
    config.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0005")
    with sqlite3.connect(path) as db:
        before = db.execute("SELECT count(*) FROM benchmark_runs").fetchone()[0]
    upgrade_to_head(url)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM benchmark_runs").fetchone()[0] == before
        assert db.execute("SELECT count(*) FROM evaluation_runs").fetchone()[0] == 0
