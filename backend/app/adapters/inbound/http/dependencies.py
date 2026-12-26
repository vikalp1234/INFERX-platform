"""What the HTTP routes need. Populated by the composition root (bootstrap)."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from pydantic import SecretStr

from app.application.dto.evaluation_limits import EvaluationLimits
from app.application.services.benchmark_jobs import BenchmarkJobs
from app.application.services.evaluation_jobs import EvaluationJobs
from app.application.services.experiment_runs import ExperimentRuns
from app.application.services.precision_matrices import PrecisionMatrices
from app.application.services.worker_broker import WorkerBroker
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
from app.application.use_cases.manage_baselines import ManageBaselines
from app.application.use_cases.model_control import ModelControl
from app.application.use_cases.read_matrix import ReadMatrix
from app.application.use_cases.run_benchmark import RunBenchmark
from app.application.use_cases.run_history import RunHistory
from app.application.use_cases.stream_generation import StreamGeneration
from app.application.use_cases.tokenize_prompt import TokenizePrompt
from app.domain.models.model_spec import ModelSpec


@dataclass
class ApiDependencies:
    tokenize_prompt: TokenizePrompt
    generate_text: GenerateText
    stream_generation: StreamGeneration
    get_model_status: GetModelStatus
    model_control: ModelControl
    run_history: RunHistory
    estimate_kv_cache: EstimateKvCache
    run_benchmark: RunBenchmark
    benchmark_history: BenchmarkHistory
    compare_benchmarks: CompareBenchmarks
    export_benchmark: ExportBenchmark
    benchmark_jobs: BenchmarkJobs
    get_resource_snapshot: GetResourceSnapshot
    experiment_catalog: ExperimentCatalog
    experiment_runs: ExperimentRuns
    get_experiment_results: GetExperimentResults
    evaluation_jobs: EvaluationJobs
    evaluation_history: EvaluationHistory
    compare_evaluations: CompareEvaluations
    export_evaluation: ExportEvaluation
    evaluation_limits: EvaluationLimits
    get_observability: GetObservability
    manage_baselines: ManageBaselines
    check_regression: CheckRegression
    estimate_cost: EstimateCost
    precision_matrices: PrecisionMatrices
    read_matrix: ReadMatrix
    worker_broker: WorkerBroker | None = None
    worker_token: SecretStr | None = None
    model_spec: ModelSpec | None = None
    max_output_tokens: int = 256
    worker_heartbeat_s: float = 2.0
    worker_heartbeat_timeout_s: float = 30.0
    worker_claim_wait_s: float = 10.0


def get_api_dependencies(request: Request) -> ApiDependencies:
    return request.app.state.api_deps


Deps = Annotated[ApiDependencies, Depends(get_api_dependencies)]
