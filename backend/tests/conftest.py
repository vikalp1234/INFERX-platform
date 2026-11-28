import pytest


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    """Never let a test touch the developer's real run database."""
    monkeypatch.setenv("INFERX_DATABASE_URL", f"sqlite:///{tmp_path / 'inferx-test.db'}")
