import os

from alembic import context
from sqlalchemy import pool

from app.adapters.outbound.persistence.tables import Base
from app.infrastructure.database.engine import build_engine

target_metadata = Base.metadata


def _url() -> str:
    url = context.config.attributes.get("url") or os.environ.get("INFERX_DATABASE_URL")
    if not url:
        raise RuntimeError("set INFERX_DATABASE_URL to run migrations from the CLI")
    return url


def run_migrations_online() -> None:
    connectable = build_engine(_url())
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


_ = pool  # keep import for tooling compatibility
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
