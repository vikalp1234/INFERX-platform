import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI

from app.adapters.inbound.http.access_log import AccessLogMiddleware
from app.adapters.inbound.http.api_key_auth import ApiKeyMiddleware
from app.adapters.inbound.http.benchmark_jobs import benchmark_jobs_router
from app.adapters.inbound.http.benchmark_matrix import benchmark_matrix_router
from app.adapters.inbound.http.benchmarks import benchmarks_router
from app.adapters.inbound.http.body_limit import BodyLimitMiddleware
from app.adapters.inbound.http.dependencies import ApiDependencies
from app.adapters.inbound.http.errors import register_error_handlers
from app.adapters.inbound.http.evaluations import evaluations_router
from app.adapters.inbound.http.experiments import experiments_router
from app.adapters.inbound.http.generate import generate_router
from app.adapters.inbound.http.health import health_router
from app.adapters.inbound.http.model import model_router
from app.adapters.inbound.http.observability import observability_router
from app.adapters.inbound.http.request_id import RequestIdMiddleware
from app.adapters.inbound.http.runs import runs_router
from app.adapters.inbound.http.stream import stream_router
from app.adapters.inbound.http.system import system_router
from app.adapters.inbound.http.tokenize import tokenize_router
from app.adapters.inbound.http.worker_routes import internal_router, public_router
from app.application.services.rate_limiter import TokenBucketLimiter
from app.bootstrap.container import Container, build_container
from app.domain.exceptions import InferxError, PersistenceUnavailableError
from app.infrastructure.config.settings import Settings
from app.infrastructure.database.migrate import upgrade_to_head
from app.infrastructure.observability.logging import configure_logging

logger = logging.getLogger(__name__)

_WORKER_RESULT_PATH = re.compile(r"/v1/internal/workers/[0-9a-f]{32}/attempts/[0-9a-f]{32}/result")


def _warn_about_access(container: Container) -> None:
    """Say at startup when the API is open in production, or closed to everyone."""
    if not container.settings.api_key_auth:
        if container.settings.env == "production":
            logger.warning("api_key_auth_disabled")
        return
    try:
        if not container.manage_api_keys.count_active():
            logger.warning("api_key_auth_without_keys")
    except InferxError as exc:
        logger.error("api_key_check_failed", extra={"error_type": type(exc).__name__})


def create_app(container: Container | None = None) -> FastAPI:
    """Build the API. The model loads at startup only when INFERX_AUTOLOAD_MODEL is true."""
    container = container or build_container(Settings())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # JSON logs with the request ID and an allow-list of fields (never prompt or output text).
        configure_logging(container.settings.log_level, sys.stderr)
        if container.settings.db_auto_migrate:
            try:
                upgrade_to_head(container.settings.database_url)
            except PersistenceUnavailableError:
                logger.error("migration_unavailable")
        _warn_about_access(container)
        try:
            interrupted = container.experiment_runs.recover()
            if interrupted:
                logger.warning("experiment_runs_interrupted", extra={"count": interrupted})
        except InferxError as exc:
            logger.error("experiment_recovery_failed", extra={"error_type": type(exc).__name__})
        interrupted_jobs = container.benchmark_jobs.recover()
        if interrupted_jobs:
            logger.warning("benchmark_jobs_interrupted", extra={"count": interrupted_jobs})
        interrupted_matrices = container.precision_matrices.recover_interrupted()
        if interrupted_matrices:
            logger.warning("matrices_interrupted", extra={"count": interrupted_matrices})
        if container.settings.autoload_model:
            try:
                container.load_model.execute()
            except InferxError as exc:
                logger.error("autoload_failed", extra={"error_type": type(exc).__name__})
        yield
        await anyio.to_thread.run_sync(container.shutdown, container.settings.shutdown_grace_s)

    production = container.settings.env == "production"
    # Interactive docs are a development aid; they are not served in production.
    app = FastAPI(
        title="INFERX",
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.state.container = container
    app.state.api_deps = ApiDependencies(
        tokenize_prompt=container.tokenize_prompt,
        generate_text=container.generate_text,
        stream_generation=container.stream_generation,
        get_model_status=container.get_model_status,
        model_control=container.model_control,
        run_history=container.run_history,
        estimate_kv_cache=container.estimate_kv_cache,
        run_benchmark=container.run_benchmark,
        benchmark_history=container.benchmark_history,
        compare_benchmarks=container.compare_benchmarks,
        export_benchmark=container.export_benchmark,
        benchmark_jobs=container.benchmark_jobs,
        get_resource_snapshot=container.get_resource_snapshot,
        experiment_catalog=container.experiment_catalog,
        experiment_runs=container.experiment_runs,
        get_experiment_results=container.get_experiment_results,
        evaluation_jobs=container.evaluation_jobs,
        evaluation_history=container.evaluation_history,
        compare_evaluations=container.compare_evaluations,
        export_evaluation=container.export_evaluation,
        evaluation_limits=container.settings.to_evaluation_limits(),
        get_observability=container.get_observability,
        manage_baselines=container.manage_baselines,
        check_regression=container.check_regression,
        estimate_cost=container.estimate_cost,
        precision_matrices=container.precision_matrices,
        read_matrix=container.read_matrix,
        worker_broker=container.worker_broker,
        worker_token=container.settings.worker_token,
        model_spec=container.settings.to_model_spec(),
        max_output_tokens=container.settings.max_new_tokens,
        worker_heartbeat_s=container.settings.worker_heartbeat_s,
        worker_heartbeat_timeout_s=container.settings.worker_heartbeat_timeout_s,
        worker_claim_wait_s=container.settings.worker_claim_wait_s,
    )
    # Added last = outermost: the request ID is set before anything else runs.
    # A dataset upload is larger than any other body: only its route gets a larger cap
    # (JSON escaping can double the dataset text).
    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=container.settings.max_body_bytes,
        overrides={"/v1/evaluations/jobs": container.settings.eval_max_dataset_bytes * 2 + 65536},
        # A worker's result carries every raw observation; only its route gets the larger cap.
        pattern_overrides=[(_WORKER_RESULT_PATH, 4 * 1024 * 1024)],
    )
    # Outside the body limit, so a refused body is never read; inside the access log.
    if container.settings.api_key_auth:
        app.add_middleware(
            ApiKeyMiddleware,
            authenticate=container.authenticate_api_key,
            limiter=TokenBucketLimiter(container.settings.api_key_requests_per_minute),
            metrics=container.metrics,
        )
    # Between the body limit and the request ID: it sees the ID and also records 413s.
    app.add_middleware(AccessLogMiddleware, metrics=container.metrics)
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(model_router)
    app.include_router(tokenize_router)
    app.include_router(generate_router)
    app.include_router(stream_router)
    app.include_router(runs_router)
    # Declared first so "/benchmarks/jobs" is not read as a benchmark ID.
    app.include_router(benchmark_jobs_router)
    app.include_router(benchmark_matrix_router)
    app.include_router(benchmarks_router)
    app.include_router(experiments_router)
    app.include_router(evaluations_router)
    app.include_router(system_router)
    app.include_router(observability_router)
    app.include_router(public_router)
    if container.worker_broker is not None:
        app.include_router(internal_router)
    return app
