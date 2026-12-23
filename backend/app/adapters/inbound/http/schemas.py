"""Typed request/response schemas (pydantic lives only in the adapter layer)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.inference.generation import GenerationConfig


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TokenizeRequest(_Request):
    prompt: str


class TokenPiece(BaseModel):
    id: int
    text: str


class TokenizeResponse(BaseModel):
    request_id: str
    token_count: int
    token_ids: list[int]
    tokens: list[TokenPiece]


class GenerateRequest(_Request):
    prompt: str
    max_new_tokens: int = 64
    temperature: float = 0.0
    top_k: int | None = None
    top_p: float | None = None
    repetition_penalty: float = 1.0
    seed: int | None = None

    def to_config(self) -> GenerationConfig:
        return GenerationConfig(
            max_new_tokens=self.max_new_tokens,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
            repetition_penalty=self.repetition_penalty,
            seed=self.seed,
        )


class GenerateResponse(BaseModel):
    request_id: str
    text: str
    finish_reason: str | None
    prompt_tokens: int
    output_tokens: int
    metrics: dict[str, Any]


class EngineResponse(BaseModel):
    name: str
    version: str
    capabilities: dict[str, bool]
    precisions: list[str] = []


class ModelStatusResponse(BaseModel):
    loaded: bool
    state: str
    model_id: str
    revision: str
    control_enabled: bool
    engine: EngineResponse


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class RunResponse(BaseModel):
    request_id: str
    created_at: datetime
    kind: str
    model_id: str
    revision: str
    status: str
    finish_reason: str | None
    error_code: str | None
    prompt_tokens: int | None
    output_tokens: int | None
    config: dict[str, Any]
    token_offsets_ns: list[int]
    ttft_ms: float | None
    tpot_ms: float | None
    decode_tps: float | None
    total_ms: float | None
    environment: dict[str, str]
    source: str


class RunListResponse(BaseModel):
    items: list[RunResponse]
    total: int
    limit: int
    offset: int


class BenchmarkRequest(GenerateRequest):
    warmup_runs: int = 1
    measured_runs: int = 5
    label: str | None = None


class MatrixRequest(_Request):
    """Greedy decoding only: any sampling field is rejected as unknown."""

    prompt: str
    max_new_tokens: int = 64
    warmup_runs: int = 1
    measured_runs: int = 5
    label: str | None = None
    precisions: list[str]

    def to_config(self) -> GenerationConfig:
        return GenerationConfig(max_new_tokens=self.max_new_tokens)


class AgreementResponse(BaseModel):
    exact_match: bool
    common_prefix_tokens: int
    output_tokens: int
    reference_tokens: int
    position_agreement: float


class MatrixVariantResponse(BaseModel):
    precision: str
    status: str
    resolved_dtype: str | None
    benchmark_id: str | None
    error_code: str | None
    agreement: AgreementResponse | None
    deterministic: bool | None
    speed: list["MetricJudgementResponse"] | None
    medians: dict[str, float | None] | None
    lengths_differ: bool | None


class MatrixResponse(BaseModel):
    matrix_id: str
    status: str
    created_at: datetime
    finished_at: datetime | None
    error_code: str | None
    prompt_sha256: str
    prompt_chars: int
    config: dict[str, Any]
    variants: list[MatrixVariantResponse]


class MatrixListResponse(BaseModel):
    items: list[MatrixResponse]


class JobResponse(BaseModel):
    job_id: str
    status: str
    created_at: datetime
    label: str | None
    completed_runs: int
    total_runs: int
    benchmark_id: str | None
    error_code: str | None
    attempts: int


class JobListResponse(BaseModel):
    items: list[JobResponse]


class BenchmarkObservationResponse(BaseModel):
    index: int
    output_tokens: int
    ttft_ms: float | None
    tpot_ms: float | None
    decode_tps: float | None
    total_ms: float
    token_offsets_ns: list[int]


class PercentileResponse(BaseModel):
    value: float | None
    n: int
    required_n: int
    reason: str | None


class MetricSummaryResponse(BaseModel):
    n: int
    min: float | None
    mean: float | None
    median: float | None
    max: float | None
    percentiles: dict[str, PercentileResponse]
    outliers: int | None


class ResourceSummaryResponse(BaseModel):
    interval_ms: int
    samples: int
    process_cpu_percent_mean: float | None
    process_cpu_percent_max: float | None
    process_rss_mb_start: float
    process_rss_mb_max: float
    process_rss_mb_end: float
    system_cpu_percent_mean: float | None
    system_ram_total_mb: float
    system_ram_available_mb_min: float
    cpu_count: int
    gpu: Literal["not captured"]
    error: str | None


class BenchmarkResponse(BaseModel):
    benchmark_id: str
    created_at: datetime
    label: str | None
    status: str
    error_code: str | None
    model_id: str
    revision: str
    prompt_tokens: int
    config: dict[str, Any]
    warmup_runs: int
    measured_runs: int
    observations: list[BenchmarkObservationResponse]
    summaries: dict[str, MetricSummaryResponse]
    environment: dict[str, str]
    limitations: list[str]
    source: str
    protocol_version: str | None
    prompt_sha256: str | None
    prompt_chars: int | None
    resources: ResourceSummaryResponse | None
    percentile_method: str
    experiment_id: str | None = None
    experiment_run_id: str | None = None
    point_index: int | None = None
    point_label: str | None = None
    kv_cache_estimate_bytes: int | None = None  # derived from model config, never measured


class BenchmarkListResponse(BaseModel):
    items: list[BenchmarkResponse]
    total: int
    limit: int
    offset: int


class MetricComparisonResponse(BaseModel):
    metric: str
    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    delta: float | None
    delta_percent: float | None


class BaselineRequest(BaseModel):
    benchmark_id: str


class BaselineResponse(BaseModel):
    name: str
    benchmark_id: str
    created_at: datetime


class BaselineListResponse(BaseModel):
    items: list[BaselineResponse]


class MetricJudgementResponse(BaseModel):
    metric: str
    direction: str
    n_baseline: int
    n_candidate: int
    median_baseline: float | None
    median_candidate: float | None
    difference: float | None
    difference_percent: float | None
    interval_low: float | None
    interval_high: float | None
    verdict: str


class RegressionResponse(BaseModel):
    baseline_name: str
    baseline_id: str
    candidate_id: str
    tolerance_percent: float
    method: str
    confidence: float
    resamples: int
    comparable: bool
    reasons: list[str]
    warnings: list[str]
    metrics: list[MetricJudgementResponse]


class CostResponse(BaseModel):
    benchmark_id: str
    estimate: bool
    hourly_price: float
    currency: str
    n_observations: int
    mean_decode_tps: float | None
    mean_total_ms: float | None
    cost_per_million_output_tokens: float | None
    cost_per_request: float | None
    assumptions: list[str]
    environment: dict[str, str]


class ComparisonResponse(BaseModel):
    a: str
    b: str
    metrics: list[MetricComparisonResponse]
    warnings: list[str]


class SystemProcessResponse(BaseModel):
    cpu_percent: float
    rss_mb: float
    threads: int


class SystemResponse(BaseModel):
    cpu_count: int
    cpu_percent: float
    ram_total_mb: float
    ram_available_mb: float


class SystemResourcesResponse(BaseModel):
    taken_at: str
    process: SystemProcessResponse
    system: SystemResponse
    gpu: Literal["not captured"]
    provenance: Literal["measured"]
    note: str


class ExperimentRequest(_Request):
    name: str
    question: str
    kind: Literal["repeat", "context_sweep"]
    prompt: str | None = None  # repeat only; hashed and discarded
    sweep_targets: list[int] | None = None  # context_sweep only
    warmup_runs: int = 1
    measured_runs: int = 20
    max_new_tokens: int | None = None  # default 64 (repeat) / 16 (context_sweep)
    temperature: float = 0.0
    top_k: int | None = None
    top_p: float | None = None
    repetition_penalty: float = 1.0
    seed: int | None = None

    def to_config(self) -> GenerationConfig:
        default = 16 if self.kind == "context_sweep" else 64
        return GenerationConfig(
            max_new_tokens=self.max_new_tokens if self.max_new_tokens is not None else default,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
            repetition_penalty=self.repetition_penalty,
            seed=self.seed,
        )


class ExperimentResponse(BaseModel):
    experiment_id: str
    name: str
    question: str
    kind: str
    created_at: datetime
    warmup_runs: int
    measured_runs: int
    config: dict[str, Any]
    prompt_sha256: str | None
    prompt_chars: int | None
    sweep_targets: list[int] | None
    sweep_filler: str | None
    sweep_filler_version: str | None


class ExperimentListResponse(BaseModel):
    items: list[ExperimentResponse]
    total: int
    limit: int
    offset: int


class ExperimentRunRequest(_Request):
    prompt: str | None = None  # required for repeat experiments, forbidden for sweeps


class ExperimentRunResponse(BaseModel):
    run_id: str
    experiment_id: str
    created_at: datetime
    finished_at: datetime | None
    status: str
    error_code: str | None
    points_planned: int
    points_done: int


class ExperimentRunListResponse(BaseModel):
    items: list[ExperimentRunResponse]


class KvCacheEstimateResponse(BaseModel):
    bytes: int
    provenance: Literal["derived"] = "derived"


class ExperimentPointResponse(BaseModel):
    point_index: int
    label: str
    target_prompt_tokens: int | None
    early_stop_runs: int
    kv_cache_estimate: KvCacheEstimateResponse | None
    benchmark: BenchmarkResponse


class ExperimentResultsResponse(BaseModel):
    experiment: ExperimentResponse
    run: ExperimentRunResponse
    points: list[ExperimentPointResponse]
    warnings: list[str]
    percentile_method: str


class EvaluationProvenanceRequest(_Request):
    name: str
    source: str
    licence: str


class EvaluationRequest(_Request):
    """Start an evaluation: exactly one of ``dataset`` (JSON Lines text) or ``sample_dataset``."""

    dataset: str | None = None
    sample_dataset: str | None = None
    provenance: EvaluationProvenanceRequest | None = None
    evaluator: str
    label: str | None = None
    max_new_tokens: int = 64
    temperature: float = 0.0
    top_k: int | None = None
    top_p: float | None = None
    repetition_penalty: float = 1.0
    seed: int | None = None

    @model_validator(mode="after")
    def _one_dataset_source(self) -> "EvaluationRequest":
        if (self.dataset is None) == (self.sample_dataset is None):
            raise ValueError("give exactly one of dataset or sample_dataset")
        if self.dataset is not None and self.provenance is None:
            raise ValueError("provenance is required with an uploaded dataset")
        return self

    def to_config(self) -> GenerationConfig:
        return GenerationConfig(
            max_new_tokens=self.max_new_tokens,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
            repetition_penalty=self.repetition_penalty,
            seed=self.seed,
        )


class EvaluationJobResponse(BaseModel):
    job_id: str
    status: str
    created_at: datetime
    label: str | None
    completed_items: int
    total_items: int
    evaluation_id: str | None
    error_code: str | None


class EvaluationJobListResponse(BaseModel):
    items: list[EvaluationJobResponse]


class DatasetProvenanceResponse(BaseModel):
    name: str
    source: str
    licence: str
    sha256: str
    item_count: int


class EvaluationItemResponse(BaseModel):
    index: int
    status: str
    score: float | None
    failure_code: str | None
    prompt_tokens: int | None
    output_tokens: int | None
    ttft_ms: float | None
    total_ms: float | None
    output_sha256: str | None


class EvaluationSummaryResponse(BaseModel):
    n_items: int
    n_scored: int
    n_failed: int
    n_not_run: int
    score_mean: float | None
    pass_rate: float | None
    ttft_ms: dict[str, PercentileResponse]
    total_ms: dict[str, PercentileResponse]
    ttft_ms_mean: float | None
    total_ms_mean: float | None
    complete: bool
    percentile_method: str


class EvaluationResponse(BaseModel):
    evaluation_id: str
    created_at: datetime
    label: str | None
    status: str
    error_code: str | None
    model_id: str
    revision: str
    evaluator_name: str
    evaluator_version: str
    dataset: DatasetProvenanceResponse
    config: dict[str, Any]
    items: list[EvaluationItemResponse]
    summary: EvaluationSummaryResponse
    environment: dict[str, str]
    limitations: list[str]
    protocol_version: str


class EvaluationListResponse(BaseModel):
    items: list[EvaluationResponse]
    total: int
    limit: int
    offset: int


class EvaluationMetricComparisonResponse(BaseModel):
    metric: str
    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    delta: float | None
    delta_percent: float | None


class EvaluationComparisonResponse(BaseModel):
    a: str
    b: str
    metrics: list[EvaluationMetricComparisonResponse]
    warnings: list[str]


class EvaluatorResponse(BaseModel):
    name: str
    version: str
    limitations: str


class EvaluatorListResponse(BaseModel):
    items: list[EvaluatorResponse]


class SampleDatasetResponse(BaseModel):
    id: str
    name: str
    item_count: int
    sha256: str
    source: str
    licence: str


class SampleDatasetListResponse(BaseModel):
    items: list[SampleDatasetResponse]


class _ObservabilityModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MetricSeriesResponse(_ObservabilityModel):
    name: str
    labels: dict[str, str]
    value: float


class HistogramBucketResponse(_ObservabilityModel):
    le: float
    count: int


class QuantileResponse(_ObservabilityModel):
    value: float | None
    n: int
    required_n: int
    reason: Literal["insufficient_samples", "above_range"] | None


class HistogramSeriesResponse(_ObservabilityModel):
    name: str
    labels: dict[str, str]
    count: int
    sum: float
    buckets: list[HistogramBucketResponse]
    p50: QuantileResponse
    p95: QuantileResponse
    p99: QuantileResponse
    method: str


class ObservabilitySummaryResponse(_ObservabilityModel):
    started_at: str
    uptime_s: float
    counters: list[MetricSeriesResponse]
    gauges: list[MetricSeriesResponse]
    histograms: list[HistogramSeriesResponse]
    internal_errors: int


class FailureEventResponse(_ObservabilityModel):
    time: str
    request_id: str
    route: str
    method: str
    status: int
    error_code: str | None
    duration_ms: float


class FailureEventListResponse(_ObservabilityModel):
    items: list[FailureEventResponse]
    dropped: int
    capacity: int


_NAME = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"


class WorkerRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(pattern=_NAME)
    engine: str = Field(min_length=1, max_length=64)
    engine_version: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=256)
    revision: str = Field(min_length=1, max_length=64)


class WorkerRegisterResponse(BaseModel):
    worker_id: str
    heartbeat_s: float
    heartbeat_timeout_s: float
    claim_wait_s: float


class WorkerHeartbeatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    completed_runs: int = Field(ge=0, le=1000)


class WorkerHeartbeatResponse(BaseModel):
    cancel: bool


class WorkerErrorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")


class WorkerResponse(BaseModel):
    worker_id: str
    name: str
    state: str
    engine: str
    engine_version: str
    model_id: str
    revision: str
    started_at: datetime
    last_contact_age_s: float
    current_attempt_id: str | None
    jobs_completed: int
    jobs_failed: int
    last_error_code: str | None


class WorkerListResponse(BaseModel):
    items: list[WorkerResponse]
