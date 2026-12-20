"""Database URL handling. The URL can hold a password: nothing here ever echoes it."""


def normalize_database_url(url: str) -> str:
    """Return the URL SQLAlchemy should use, or raise ``ValueError`` with a fixed message.

    ``sqlite:``, ``sqlite+pysqlite:`` and ``postgresql+psycopg:`` are kept; ``postgresql:`` and
    ``postgres:`` are rewritten to the psycopg 3 driver. Anything else is rejected without
    quoting the input.
    """
    if url.startswith(("sqlite:", "sqlite+pysqlite:", "postgresql+psycopg:")):
        return url
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    raise ValueError("unsupported database URL: use sqlite or postgresql")
