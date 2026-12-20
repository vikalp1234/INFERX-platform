import pytest

from app.infrastructure.database.url import normalize_database_url


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("sqlite:///./data/inferx.db", "sqlite:///./data/inferx.db"),
        ("sqlite://", "sqlite://"),
        ("sqlite+pysqlite:///./data/x.db", "sqlite+pysqlite:///./data/x.db"),
        ("postgresql+psycopg://u@h:5432/d", "postgresql+psycopg://u@h:5432/d"),
        ("postgresql://u@h/d", "postgresql+psycopg://u@h/d"),
        ("postgres://u@h/d?sslmode=require", "postgresql+psycopg://u@h/d?sslmode=require"),
    ],
)
def test_supported_urls_are_normalised(raw, expected):
    assert normalize_database_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "mysql://user:SECRETPW@dbhost/db",
        "postgresql+asyncpg://user:SECRETPW@dbhost/db",
        "notaurl-SECRETPW",
        "",
    ],
)
def test_unsupported_urls_are_rejected_without_echoing_the_input(raw):
    with pytest.raises(ValueError) as info:
        normalize_database_url(raw)
    text = str(info.value) + repr(info.value)
    assert "SECRETPW" not in text and "dbhost" not in text
    assert "sqlite or postgresql" in str(info.value)
