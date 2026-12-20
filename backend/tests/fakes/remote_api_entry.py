"""A real API process in ``remote`` mode with a fake model, for crash and restart tests.

Run from backend/:  python -m tests.fakes.remote_api_entry --port 8123 --db /tmp/x.db
The worker token comes from INFERX_WORKER_TOKEN. Prints READY once it accepts connections.
"""

import argparse
import asyncio

import uvicorn

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution


class _ReadyServer(uvicorn.Server):
    async def startup(self, sockets=None) -> None:  # type: ignore[no-untyped-def]
        await super().startup(sockets)
        print("READY", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite:///{args.db}",
        benchmark_execution="remote",
        worker_heartbeat_s=0.1,
        worker_heartbeat_timeout_s=2.0,
        worker_claim_wait_s=0.3,
        shutdown_grace_s=1.0,
    )
    container = build_container(settings, FakeModelExecution())
    container.load_model.execute()
    config = uvicorn.Config(
        create_app(container), host="127.0.0.1", port=args.port, log_level="warning"
    )
    asyncio.run(_ReadyServer(config).serve())


if __name__ == "__main__":
    main()
