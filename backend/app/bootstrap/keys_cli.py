"""Manage API keys on the server. No HTTP route does this.

Usage: uv run python -m app.bootstrap.keys_cli create --name laptop [--expires-days 90]
       uv run python -m app.bootstrap.keys_cli list
       uv run python -m app.bootstrap.keys_cli revoke <id>
Exit codes: 0 success, 1 expected INFERX error, 2 unexpected error.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.adapters.outbound.persistence.sqlalchemy_api_key_repository import (
    SqlAlchemyApiKeyRepository,
)
from app.application.use_cases.manage_api_keys import ManageApiKeys
from app.domain.exceptions import InferxError
from app.infrastructure.config.settings import Settings
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.database.migrate import upgrade_to_head
from app.infrastructure.database.url import normalize_database_url


def describe_database(url: str) -> str:
    """Which database is in use, without anything from a URL that could be a credential."""
    parsed = make_url(normalize_database_url(url))
    backend = parsed.get_backend_name()
    if backend == "sqlite" and parsed.database and parsed.database != ":memory:":
        return f"database: {Path(parsed.database).resolve()}"
    return f"database: {backend}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="inferx-keys")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a key and print it once")
    create.add_argument("--name", required=True)
    create.add_argument("--expires-days", type=int, default=None)
    commands.add_parser("list", help="list keys (never the key itself)")
    revoke = commands.add_parser("revoke", help="revoke a key by id")
    revoke.add_argument("key_id")
    return parser


def _run(args: argparse.Namespace, keys: ManageApiKeys) -> None:
    if args.command == "create":
        key, presented = keys.create(args.name, args.expires_days)
        print(presented)
        print(f"id {key.key_id}: shown only now, store it safely", file=sys.stderr)
    elif args.command == "list":
        for key, state in keys.list():
            expires = key.expires_at.isoformat() if key.expires_at else "never"
            print(
                f"{key.key_id}  {state.value:<7}  created {key.created_at.isoformat()}  "
                f"expires {expires}  {key.name}"
            )
    else:
        keys.revoke(args.key_id)
        print(f"revoked {args.key_id}", file=sys.stderr)


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = settings or Settings()
        print(describe_database(settings.database_url), file=sys.stderr)
        if settings.db_auto_migrate:
            upgrade_to_head(settings.database_url)
        engine = build_engine(settings.database_url)
        try:
            repository = SqlAlchemyApiKeyRepository(build_session_factory(engine))
            _run(args, ManageApiKeys(repository, lambda: datetime.now(UTC)))
        finally:
            engine.dispose()
        return 0
    except InferxError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: unexpected failure ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
