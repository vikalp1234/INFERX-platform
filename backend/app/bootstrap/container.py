import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from app.adapters.outbound.inference.transformers_adapter import TransformersInferenceAdapter
from app.adapters.outbound.persistence.sqlalchemy_api_key_repository import (
    SqlAlchemyApiKeyRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_baseline_repository import (
    SqlAlchemyBaselineRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_benchmark_job_repository import (
    SqlAlchemyBenchmarkJobRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_benchmark_repository import (
    SqlAlchemyBenchmarkRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_evaluation_repository import (
    SqlAlchemyEvaluationRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_experiment_repository import (
    SqlAlchemyExperimentRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_matrix_repository import (
    SqlAlchemyMatrixRepository,
)
from app.adapters.outbound.persistence.sqlalchemy_run_repository import SqlAlchemyRunRepository
from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.application.ports.outbound.api_key_repository import ApiKeyRepository
from app.application.ports.outbound.baseline_repository import BaselineRepository
from app.application.ports.outbound.benchmark_job_repository import BenchmarkJobRepository
from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort
from app.application.ports.outbound.evaluation_repository import EvaluationRepository
from app.application.ports.outbound.experiment_repository import ExperimentRepository
from app.application.ports.outbound.matrix_repository import MatrixRepository
from app.application.ports.outbound.metrics import MetricsPort
from app.application.ports.outbound.model_execution import ModelExecutionPort
from app.application.ports.outbound.resource_probe import ResourceProbePort
from app.application.ports.outbound.run_repository import RunRepository
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.capability_guard import CapabilityGuard
from app.application.services.evaluation_jobs import EvaluationJobs
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.services.experiment_runs import ExperimentRuns
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.precision_matrices import PrecisionMatrices
from app.application.services.precision_probe import PrecisionAwareProbe
from app.application.services.remote_benchmark_worker import RemoteBenchmarkWorker
from app.application.services.request_gate import RequestGate
from app.application.services.resource_sampler import ResourceSampler
from app.application.services.retrying_benchmark_worker import RetryingBenchmarkWorker
from app.application.services.run_recorder import RunRecorder
from app.application.services.worker_broker import BrokerConfig, WorkerBroker
from app.application.use_cases.authenticate_api_key import AuthenticateApiKey
from app.application.use_cases.benchmark_history import BenchmarkHistory
from app.application.use_cases.check_regression import CheckRegression
from app.application.use_cases.compare_benchmarks import CompareBenchmarks
from app.application.use_cases.compare_evaluations import CompareEvaluations
from app.application.use_cases.estimate_cost import EstimateCost
from app.application.use_cases.estimate_kv_cache import EstimateKvCache
from app.application.use_cases.evaluation_history import EvaluationHistory
from app.application.use_cases.experiment_catalog import ExperimentCatalog
from app.application.use_cases.export_benchmark import ExportBenchmark
from app.application.use_cases.export_evaluation import ExportEvaluation
from app.application.use_cases.generate_text import GenerateText
from app.application.use_cases.get_experiment_results import GetExperimentResults
from app.application.use_cases.get_model_status import GetModelStatus
from app.application.use_cases.get_observability import GetObservability
from app.application.use_cases.get_resource_snapshot import GetResourceSnapshot
from app.application.use_cases.load_model import LoadModel
from app.application.use_cases.manage_api_keys import ManageApiKeys
from app.application.use_cases.manage_baselines import ManageBaselines
from app.application.use_cases.model_control import ModelControl
from app.application.use_cases.read_matrix import ReadMatrix
from app.application.use_cases.run_benchmark import RunBenchmark
from app.application.use_cases.run_evaluation import RunEvaluation
from app.application.use_cases.run_history import RunHistory
from app.application.use_cases.stream_generation import StreamGeneration
from app.application.use_cases.tokenize_prompt import TokenizePrompt
from app.application.use_cases.unload_model import UnloadModel
from app.bootstrap import worker_main
from app.domain.models.lifecycle import ModelState
from app.infrastructure.config.settings import Settings
from app.infrastructure.database.engine import build_engine, build_session_factory
from app.infrastructure.observability.metrics import InMemoryMetrics
from app.infrastructure.runtime.psutil_resource_probe import PsutilResourceProbe
from app.infrastructure.runtime.system_environment_probe import SystemEnvironmentProbe

logger = logging.getLogger(__name__)


def _noop() -> None:
    return None


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Container:
    settings: Settings
    execution: ModelExecutionPort
    lifecycle: ModelLifecycleService
    load_model: LoadModel
    unload_model: UnloadModel
    model_control: ModelControl
    tokenize_prompt: TokenizePrompt
    generate_text: GenerateText
    estimate_kv_cache: EstimateKvCache
    gate: RequestGate
    stream_generation: StreamGeneration
    run_history: RunHistory
    get_model_status: GetModelStatus
    run_benchmark: RunBenchmark
    benchmark_history: BenchmarkHistory
    compare_benchmarks: CompareBenchmarks
    export_benchmark: ExportBenchmark
    benchmark_jobs: BenchmarkJobs
    get_resource_snapshot: GetResourceSnapshot
    experiment_catalog: ExperimentCatalog
    experiment_runs: ExperimentRuns
    get_experiment_results: GetExperimentResults
    run_evaluation: RunEvaluation
    evaluation_jobs: EvaluationJobs
    evaluation_history: EvaluationHistory
    compare_evaluations: CompareEvaluations
    export_evaluation: ExportEvaluation
    metrics: MetricsPort
    get_observability: GetObservability
    manage_baselines: ManageBaselines
    check_regression: CheckRegression
    estimate_cost: EstimateCost
    precision_matrices: PrecisionMatrices
    read_matrix: ReadMatrix
    manage_api_keys: ManageApiKeys
    authenticate_api_key: AuthenticateApiKey
    worker_broker: WorkerBroker | None = None
    dispose: Callable[[], None] = _noop

    def shutdown(self, grace_s: float) -> None:
        """Stop accepting work's tail: cancel streams and jobs, wait up to ``grace_s`` for the
        gate to drain, unload the model if idle and dispose the engine. Never raises."""
        logger.info("shutdown_started")
        self.benchmark_jobs.cancel_all()
        self.precision_matrices.cancel_all()
        self.experiment_runs.cancel_all()
        self.evaluation_jobs.cancel_all()
        self.stream_generation.cancel_all()
        deadline = time.monotonic() + grace_s
        while time.monotonic() < deadline and (
            self.gate.running > 0
            or self.gate.waiting > 0
            or not self.benchmark_jobs.wait_idle(0)
            or not self.precision_matrices.wait_idle(0)
            or not self.experiment_runs.wait_idle(0)
            or not self.evaluation_jobs.wait_idle(0)
        ):
            time.sleep(0.02)
        if self.lifecycle.state is ModelState.READY:
            try:
                self.lifecycle.unload()
            except Exception as exc:
                logger.error("shutdown_unload_failed", extra={"error_type": type(exc).__name__})
        try:
            self.dispose()
        except Exception as exc:
            logger.error("shutdown_dispose_failed", extra={"error_type": type(exc).__name__})
        logger.info("shutdown_finished")


ENGINES: dict[str, Callable[[Settings], ModelExecutionPort]] = {
    "transformers": lambda settings: TransformersInferenceAdapter(device=settings.device),
}


def _build_execution(settings: Settings) -> ModelExecutionPort:
    factory = ENGINES.get(settings.engine)
    if factory is None:
        raise ValueError(
            f"unknown engine {settings.engine!r}; registered: {', '.join(sorted(ENGINES))}"
        )
    return factory(settings)


def build_container(
    settings: Settings,
    execution: ModelExecutionPort | None = None,
    run_repository: RunRepository | None = None,
    benchmark_repository: BenchmarkRepository | None = None,
    resource_probe: ResourceProbePort | None = None,
    experiment_repository: ExperimentRepository | None = None,
    evaluation_repository: EvaluationRepository | None = None,
    benchmark_job_repository: BenchmarkJobRepository | None = None,
    baseline_repository: BaselineRepository | None = None,
    matrix_repository: MatrixRepository | None = None,
    api_key_repository: ApiKeyRepository | None = None,
    benchmark_worker: BenchmarkWorkerPort | None = None,
) -> Container:
    """Composition root: the only place concrete adapters are chosen."""
    worker_broker: WorkerBroker | None = None
    if settings.benchmark_execution == "remote":
        token = settings.worker_token
        if token is None or len(token.get_secret_value()) < 32:
            # Checked here, not in Settings: a pydantic error would print the rejected value.
            raise ValueError(
                "INFERX_WORKER_TOKEN must be set to at least 32 characters for remote workers"
            )
        worker_broker = WorkerBroker(
            BrokerConfig(
                heartbeat_timeout_s=settings.worker_heartbeat_timeout_s,
                job_timeout_s=settings.worker_job_timeout_s,
                cancel_grace_s=settings.shutdown_grace_s,
                claim_wait_s=settings.worker_claim_wait_s,
            ),
            settings.to_model_spec(),
        )
        if benchmark_worker is None:
            benchmark_worker = RemoteBenchmarkWorker(worker_broker)
    # A worker process builds its own engine, so it is used only with the real engine (or an
    # explicitly injected worker); tests that inject a fake engine measure in-process.
    if benchmark_worker is None and execution is None and settings.benchmark_execution == "process":
        benchmark_worker = SubprocessBenchmarkWorker(
            partial(worker_main.main, settings=settings),
            heartbeat_timeout_s=settings.worker_heartbeat_timeout_s,
            job_timeout_s=settings.worker_job_timeout_s,
            cancel_grace_s=settings.shutdown_grace_s,
        )
    execution = execution or _build_execution(settings)
    caps = execution.capabilities()
    dispose: Callable[[], None] = _noop
    if (
        run_repository is None
        or benchmark_repository is None
        or experiment_repository is None
        or evaluation_repository is None
        or benchmark_job_repository is None
        or baseline_repository is None
        or matrix_repository is None
        or api_key_repository is None
    ):
        engine = build_engine(settings.database_url)
        dispose = engine.dispose
        sessions = build_session_factory(engine)
        run_repository = run_repository or SqlAlchemyRunRepository(sessions)
        benchmark_repository = benchmark_repository or SqlAlchemyBenchmarkRepository(sessions)
        experiment_repository = experiment_repository or SqlAlchemyExperimentRepository(sessions)
        evaluation_repository = evaluation_repository or SqlAlchemyEvaluationRepository(sessions)
        benchmark_job_repository = benchmark_job_repository or SqlAlchemyBenchmarkJobRepository(
            sessions
        )
        baseline_repository = baseline_repository or SqlAlchemyBaselineRepository(sessions)
        matrix_repository = matrix_repository or SqlAlchemyMatrixRepository(sessions)
        api_key_repository = api_key_repository or SqlAlchemyApiKeyRepository(sessions)
    manage_baselines = ManageBaselines(benchmark_repository, baseline_repository)
    registry = InMemoryMetrics(settings.event_buffer_size)
    recorder = RunRecorder(
        run_repository,
        PrecisionAwareProbe(
            SystemEnvironmentProbe(settings.device, caps.engine, caps.engine_version), execution
        ),
        settings.to_model_spec(),
        metrics=registry,
    )
    limits = settings.to_input_limits()
    gate = RequestGate(settings.to_gate_config(), metrics=registry)
    guard = CapabilityGuard(execution)
    lifecycle = ModelLifecycleService(
        execution,
        settings.to_model_spec(),
        load_timeout_s=settings.model_load_timeout_s,
        unload_timeout_s=settings.model_unload_timeout_s,
        metrics=registry,
        precision=settings.model_precision,
    )
    probe = PrecisionAwareProbe(
        SystemEnvironmentProbe(settings.device, caps.engine, caps.engine_version), execution
    )
    resource_probe = resource_probe or PsutilResourceProbe()
    run_benchmark = RunBenchmark(
        execution,
        limits,
        gate,
        lifecycle,
        benchmark_repository,
        probe,
        settings.to_model_spec(),
        sampler=ResourceSampler(resource_probe, settings.resource_sample_interval_ms),
        guard=guard,
        metrics=registry,
    )
    job_runner = run_benchmark
    if benchmark_worker is not None:
        job_runner = RunBenchmark(
            execution,
            limits,
            gate,
            lifecycle,
            benchmark_repository,
            probe,
            settings.to_model_spec(),
            guard=guard,
            metrics=registry,
            measurer=RetryingBenchmarkWorker(
                benchmark_worker, settings.worker_max_attempts, registry
            ),
        )
    slot = ExclusiveJobSlot()
    # A matrix measures each variant in its own worker process; a remote worker's precision is
    # fixed when it is started, so remote mode (and inline mode) cannot run one.
    precision_matrices = PrecisionMatrices(
        job_runner,
        matrix_repository,
        slot,
        enabled=benchmark_worker is not None and settings.benchmark_execution != "remote",
        metrics=registry,
    )
    run_evaluation = RunEvaluation(
        execution,
        limits,
        gate,
        lifecycle,
        evaluation_repository,
        probe,
        settings.to_model_spec(),
        guard=guard,
        metrics=registry,
    )
    experiment_runs: ExperimentRuns  # assigned below; the catalog only needs its is_active
    experiment_catalog = ExperimentCatalog(
        experiment_repository,
        benchmark_repository,
        lambda experiment_id: experiment_runs.is_active(experiment_id),
        limits,
    )
    experiment_runs = ExperimentRuns(
        experiment_catalog,
        experiment_repository,
        run_benchmark,
        EstimateKvCache(execution, guard),
        lambda text: execution.tokenize(text).count,
        limits,
        slot,
        guard=guard,
        metrics=registry,
    )
    return Container(
        settings=settings,
        execution=execution,
        lifecycle=lifecycle,
        load_model=LoadModel(lifecycle),
        unload_model=UnloadModel(lifecycle),
        model_control=ModelControl(lifecycle, settings.model_control_enabled),
        tokenize_prompt=TokenizePrompt(execution, limits),
        generate_text=GenerateText(execution, limits, gate, lifecycle, recorder, guard),
        estimate_kv_cache=EstimateKvCache(execution, guard),
        gate=gate,
        run_history=RunHistory(run_repository),
        stream_generation=StreamGeneration(execution, limits, gate, lifecycle, recorder, guard),
        get_model_status=GetModelStatus(
            lifecycle, settings.to_model_spec(), settings.model_control_enabled, caps
        ),
        run_benchmark=run_benchmark,
        benchmark_history=BenchmarkHistory(benchmark_repository),
        compare_benchmarks=CompareBenchmarks(benchmark_repository),
        export_benchmark=ExportBenchmark(benchmark_repository),
        benchmark_jobs=BenchmarkJobs(
            job_runner,
            slot=slot,
            metrics=registry,
            repository=benchmark_job_repository,
            preflight=None if worker_broker is None else worker_broker.require_idle,
        ),
        get_resource_snapshot=GetResourceSnapshot(resource_probe),
        experiment_catalog=experiment_catalog,
        experiment_runs=experiment_runs,
        get_experiment_results=GetExperimentResults(experiment_repository, benchmark_repository),
        run_evaluation=run_evaluation,
        evaluation_jobs=EvaluationJobs(run_evaluation, slot=slot, metrics=registry),
        evaluation_history=EvaluationHistory(evaluation_repository),
        compare_evaluations=CompareEvaluations(evaluation_repository),
        export_evaluation=ExportEvaluation(evaluation_repository),
        metrics=registry,
        get_observability=GetObservability(registry),
        manage_baselines=manage_baselines,
        check_regression=CheckRegression(benchmark_repository, manage_baselines),
        estimate_cost=EstimateCost(benchmark_repository),
        precision_matrices=precision_matrices,
        read_matrix=ReadMatrix(matrix_repository, benchmark_repository),
        manage_api_keys=ManageApiKeys(api_key_repository, _utcnow),
        authenticate_api_key=AuthenticateApiKey(api_key_repository, _utcnow),
        dispose=dispose,
        worker_broker=worker_broker,
    )
