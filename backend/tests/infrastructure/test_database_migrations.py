import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.adapters.outbound.persistence.tables import Base
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.database.engine import build_engine
from app.infrastructure.database.migrate import upgrade_to_head
from tests.database import database_url


def test_upgrade_creates_table_and_is_idempotent(tmp_path):
    url = database_url(tmp_path, "a.db")
    upgrade_to_head(url)
    upgrade_to_head(url)
    tables = set(inspect(build_engine(url)).get_table_names())
    assert {"inference_runs", "benchmark_runs", "alembic_version"} <= tables


def test_migrated_schema_matches_orm_metadata(tmp_path):
    url = database_url(tmp_path, "b.db")
    upgrade_to_head(url)
    with build_engine(url).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_missing_parent_directory_is_created(tmp_path):
    url = f"sqlite:///{tmp_path / 'nested' / 'dir' / 'c.db'}"
    upgrade_to_head(url)
    assert (tmp_path / "nested" / "dir" / "c.db").exists()


def test_corrupt_database_file_raises_safe_error(tmp_path):
    path = tmp_path / "bad.db"
    path.write_bytes(b"this is not a sqlite database" * 100)
    with pytest.raises(PersistenceUnavailableError) as info:
        upgrade_to_head(f"sqlite:///{path}")
    assert str(tmp_path) not in str(info.value)


def test_no_column_can_hold_prompt_or_response_text():
    columns = {c.name for c in Base.metadata.tables["inference_runs"].columns}
    assert not {"prompt", "text", "response", "output", "token_ids", "content"} & columns


def test_no_benchmark_column_can_hold_prompt_or_response_text():
    columns = {c.name for c in Base.metadata.tables["benchmark_runs"].columns}
    assert not {"prompt", "text", "response", "output", "token_ids", "content"} & columns


def test_downgrade_to_0001_drops_only_benchmark_runs(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'd.db'}"
    upgrade_to_head(url)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.downgrade(config, "0001")
    tables = set(inspect(build_engine(url)).get_table_names())
    assert "inference_runs" in tables and "benchmark_runs" not in tables


def test_0003_adds_protocol_columns_and_keeps_legacy_rows_readable(tmp_path):
    from datetime import UTC, datetime
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    url = f"sqlite:///{tmp_path / 'm.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0002")
    engine = build_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into benchmark_runs (benchmark_id, created_at, status, model_id, revision,"
                " prompt_tokens, config, warmup_runs, measured_runs, observations, environment,"
                " limitations, source) values ('old', :t, 'completed', 'm', 'r', 1, '{}', 0, 0,"
                " '[]', '{}', '[]', 'live')"
            ),
            {"t": datetime(2026, 11, 29, tzinfo=UTC)},
        )
    command.upgrade(config, "0003")
    columns = {c["name"] for c in inspect(engine).get_columns("benchmark_runs")}
    assert {"protocol_version", "prompt_sha256", "prompt_chars"} <= columns
    with engine.connect() as conn:
        row = conn.execute(
            text("select protocol_version, prompt_sha256, prompt_chars from benchmark_runs")
        ).one()
    assert tuple(row) == (None, None, None)
    command.downgrade(config, "0002")
    assert "protocol_version" not in {
        c["name"] for c in inspect(engine).get_columns("benchmark_runs")
    }


def test_0004_adds_resources_column_and_keeps_existing_rows_null(tmp_path):
    from datetime import UTC, datetime
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    url = f"sqlite:///{tmp_path / 'm4.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0003")
    engine = build_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into benchmark_runs (benchmark_id, created_at, status, model_id, revision,"
                " prompt_tokens, config, warmup_runs, measured_runs, observations, environment,"
                " limitations, source, protocol_version) values ('p1', :t, 'completed', 'm', 'r',"
                " 1, '{}', 0, 0, '[]', '{}', '[]', 'live', 'inferx-bench-1')"
            ),
            {"t": datetime(2026, 12, 1, tzinfo=UTC)},
        )
    command.upgrade(config, "0004")
    assert "resources" in {c["name"] for c in inspect(engine).get_columns("benchmark_runs")}
    with engine.connect() as conn:
        row = conn.execute(text("select resources, protocol_version from benchmark_runs")).one()
    assert tuple(row) == (None, "inferx-bench-1")
    command.downgrade(config, "0003")
    assert "resources" not in {c["name"] for c in inspect(engine).get_columns("benchmark_runs")}


def test_0005_creates_experiment_tables_and_tags_without_touching_rows(tmp_path):
    from datetime import UTC, datetime
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    url = f"sqlite:///{tmp_path / 'm5.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0004")
    engine = build_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into benchmark_runs (benchmark_id, created_at, status, model_id, revision,"
                " prompt_tokens, config, warmup_runs, measured_runs, observations, environment,"
                " limitations, source) values ('old', :t, 'completed', 'm', 'r', 1, '{}', 0, 0,"
                " '[]', '{}', '[]', 'live')"
            ),
            {"t": datetime(2026, 12, 1, tzinfo=UTC)},
        )
    command.upgrade(config, "0005")
    inspector = inspect(engine)
    assert {"experiments", "experiment_runs"} <= set(inspector.get_table_names())
    columns = {c["name"] for c in inspector.get_columns("benchmark_runs")}
    assert {
        "experiment_id", "experiment_run_id", "point_index", "point_label",
        "kv_cache_estimate_bytes",
    } <= columns  # fmt: skip
    with engine.connect() as conn:
        row = conn.execute(
            text("select experiment_id, experiment_run_id, point_index from benchmark_runs")
        ).one()
    assert tuple(row) == (None, None, None)
    command.downgrade(config, "0004")
    inspector = inspect(engine)
    assert "experiments" not in inspector.get_table_names()
    assert "experiment_id" not in {c["name"] for c in inspector.get_columns("benchmark_runs")}


def test_0008_creates_and_drops_only_the_baselines_table(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'm8.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0007")
    engine = build_engine(url)
    assert "benchmark_baselines" not in inspect(engine).get_table_names()
    command.upgrade(config, "0008")
    tables = set(inspect(engine).get_table_names())
    assert {"benchmark_baselines", "benchmark_runs", "benchmark_jobs"} <= tables
    command.downgrade(config, "0007")
    tables = set(inspect(engine).get_table_names())
    assert "benchmark_baselines" not in tables and "benchmark_runs" in tables


def test_0009_creates_and_drops_only_the_matrices_table(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'm9.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0008")
    engine = build_engine(url)
    assert "benchmark_matrices" not in inspect(engine).get_table_names()
    command.upgrade(config, "0009")
    tables = set(inspect(engine).get_table_names())
    assert {"benchmark_matrices", "benchmark_baselines", "benchmark_jobs"} <= tables
    command.downgrade(config, "0008")
    tables = set(inspect(engine).get_table_names())
    assert "benchmark_matrices" not in tables and "benchmark_baselines" in tables


def test_0010_creates_and_drops_only_the_api_keys_table(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'm10.db'}"
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[2] / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "0009")
    engine = build_engine(url)
    assert "api_keys" not in inspect(engine).get_table_names()
    command.upgrade(config, "0010")
    tables = set(inspect(engine).get_table_names())
    assert {"api_keys", "benchmark_matrices", "benchmark_baselines"} <= tables
    command.downgrade(config, "0009")
    tables = set(inspect(engine).get_table_names())
    assert "api_keys" not in tables and "benchmark_matrices" in tables
