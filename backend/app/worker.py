"""``python -m app.worker``: start a standalone benchmark worker. See docs/worker-operations.md."""

from app.bootstrap.worker_cli import main

if __name__ == "__main__":
    raise SystemExit(main())
