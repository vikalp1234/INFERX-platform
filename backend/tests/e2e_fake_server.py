"""Real uvicorn process for the frontend end-to-end tests: the actual FastAPI app, the real
HTTP/SSE stack and SQLite, but the fake model and the REAL psutil resource probe (this file
lives under tests/, never in app/).

Run from backend/:  uv run python -m tests.e2e_fake_server --port 8123 --db /tmp/e2e.db
Prints READY once the server accepts connections.
"""

import argparse
import asyncio
from functools import partial

import uvicorn

from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.fakes import worker_targets
from tests.fakes.fake_model_execution import FakeModelExecution


class _ReadyServer(uvicorn.Server):
    async def startup(self, sockets=None) -> None:  # type: ignore[no-untyped-def]
        await super().startup(sockets)
        print("READY", flush=True)


def build_app(
    db_path: str, max_waiting: int, delay_s: float, n_pieces: int, generate_delay_s: float
):
    settings = Settings(
        _env_file=None,
        env="test",
        database_url=f"sqlite:///{db_path}",
        model_control_enabled=True,
        max_waiting_requests=max_waiting,
        resource_sample_interval_ms=50,  # real psutil probe; short runs still get samples
    )
    fake = FakeModelExecution(delay_s=delay_s, n_pieces=n_pieces, generate_delay_s=generate_delay_s)
    # Benchmark jobs cross a real process boundary here too (same fake model, same delays).
    worker = SubprocessBenchmarkWorker(
        partial(worker_targets.e2e, generate_delay_s=generate_delay_s, n_pieces=n_pieces),
        heartbeat_timeout_s=30.0,
        job_timeout_s=300.0,
        cancel_grace_s=5.0,
    )
    return create_app(build_container(settings, fake, benchmark_worker=worker))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--max-waiting", type=int, default=1)
    parser.add_argument("--delay-s", type=float, default=0.05)
    parser.add_argument("--n-pieces", type=int, default=60)
    parser.add_argument("--generate-delay-s", type=float, default=0.05)
    args = parser.parse_args()
    app = build_app(args.db, args.max_waiting, args.delay_s, args.n_pieces, args.generate_delay_s)
    config = uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning")
    asyncio.run(_ReadyServer(config).serve())


if __name__ == "__main__":
    main()
