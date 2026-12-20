import dataclasses
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    BaselineListResponse,
    BaselineRequest,
    BaselineResponse,
    BenchmarkListResponse,
    BenchmarkObservationResponse,
    BenchmarkRequest,
    BenchmarkResponse,
    ComparisonResponse,
    CostResponse,
    MetricComparisonResponse,
    MetricJudgementResponse,
    MetricSummaryResponse,
    RegressionResponse,
    ResourceSummaryResponse,
)
from app.application.use_cases.compare_benchmarks import BenchmarkComparison
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.benchmarks.resources import ResourceSummary
from app.domain.benchmarks.statistics import PERCENTILE_METHOD

benchmarks_router = APIRouter(prefix="/v1")


def benchmark_response(record: BenchmarkRecord) -> BenchmarkResponse:
    return BenchmarkResponse(
        benchmark_id=record.benchmark_id,
        created_at=record.created_at,
        label=record.label,
        status=record.status,
        error_code=record.error_code,
        model_id=record.model_id,
        revision=record.revision,
        prompt_tokens=record.prompt_tokens,
        config=dict(record.config),
        warmup_runs=record.warmup_runs,
        measured_runs=record.measured_runs,
        observations=[
            BenchmarkObservationResponse(
                **{**dataclasses.asdict(o), "token_offsets_ns": list(o.token_offsets_ns)}
            )
            for o in record.observations
        ],
        summaries={
            name: MetricSummaryResponse(**dataclasses.asdict(s))
            for name, s in record.summaries.items()
        },
        environment=dict(record.environment),
        limitations=list(record.limitations),
        source=record.source,
        protocol_version=record.protocol_version,
        prompt_sha256=record.prompt_sha256,
        prompt_chars=record.prompt_chars,
        resources=_resources(record.resources),
        percentile_method=PERCENTILE_METHOD,
        experiment_id=record.experiment_id,
        experiment_run_id=record.experiment_run_id,
        point_index=record.point_index,
        point_label=record.point_label,
        kv_cache_estimate_bytes=record.kv_cache_estimate_bytes,
    )


def _resources(r: ResourceSummary | None) -> ResourceSummaryResponse | None:
    """MB and CPU values are rounded to 0.1 here, in the response mapper only."""
    if r is None:
        return None

    def one(v: float | None) -> float | None:
        return None if v is None else round(v, 1)

    return ResourceSummaryResponse(
        interval_ms=r.interval_ms,
        samples=r.samples,
        process_cpu_percent_mean=one(r.process_cpu_percent_mean),
        process_cpu_percent_max=one(r.process_cpu_percent_max),
        process_rss_mb_start=round(r.process_rss_mb_start, 1),
        process_rss_mb_max=round(r.process_rss_mb_max, 1),
        process_rss_mb_end=round(r.process_rss_mb_end, 1),
        system_cpu_percent_mean=one(r.system_cpu_percent_mean),
        system_ram_total_mb=round(r.system_ram_total_mb, 1),
        system_ram_available_mb_min=round(r.system_ram_available_mb_min, 1),
        cpu_count=r.cpu_count,
        gpu=r.gpu,
        error=r.error,
    )


def _comparison(c: BenchmarkComparison) -> ComparisonResponse:
    return ComparisonResponse(
        a=c.a,
        b=c.b,
        metrics=[MetricComparisonResponse(**dataclasses.asdict(m)) for m in c.metrics],
        warnings=list(c.warnings),
    )


@benchmarks_router.post("/benchmarks", response_model=BenchmarkResponse)
def runbenchmark_response(body: BenchmarkRequest, deps: Deps) -> BenchmarkResponse:
    record = deps.run_benchmark.execute(
        body.prompt, body.to_config(), body.warmup_runs, body.measured_runs, body.label
    )
    return benchmark_response(record)


@benchmarks_router.get("/benchmarks", response_model=BenchmarkListResponse)
def list_benchmarks(
    deps: Deps,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BenchmarkListResponse:
    page = deps.benchmark_history.list(limit, offset)
    return BenchmarkListResponse(
        items=[benchmark_response(r) for r in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


# The static paths below are declared before /benchmarks/{benchmark_id} so that "compare",
# "baselines", "regression" and "cost" are not read as an ID.
@benchmarks_router.put("/benchmarks/baselines/{name}", response_model=BaselineResponse)
def put_baseline(name: str, body: BaselineRequest, deps: Deps) -> BaselineResponse:
    return BaselineResponse(
        **dataclasses.asdict(deps.manage_baselines.put(name, body.benchmark_id))
    )


@benchmarks_router.get("/benchmarks/baselines", response_model=BaselineListResponse)
def list_baselines(deps: Deps) -> BaselineListResponse:
    return BaselineListResponse(
        items=[BaselineResponse(**dataclasses.asdict(b)) for b in deps.manage_baselines.list()]
    )


@benchmarks_router.get("/benchmarks/baselines/{name}", response_model=BaselineResponse)
def get_baseline(name: str, deps: Deps) -> BaselineResponse:
    return BaselineResponse(**dataclasses.asdict(deps.manage_baselines.get(name)))


@benchmarks_router.delete("/benchmarks/baselines/{name}", status_code=204)
def delete_baseline(name: str, deps: Deps) -> Response:
    deps.manage_baselines.delete(name)
    return Response(status_code=204)


@benchmarks_router.get("/benchmarks/regression", response_model=RegressionResponse)
def check_regression(
    baseline: str,
    candidate: str,
    deps: Deps,
    tolerance_percent: Annotated[float, Query(ge=0, le=100)] = 5.0,
) -> RegressionResponse:
    result = deps.check_regression.execute(baseline, candidate, tolerance_percent)
    return RegressionResponse(
        baseline_name=result.baseline_name,
        baseline_id=result.baseline_id,
        candidate_id=result.candidate_id,
        tolerance_percent=result.tolerance_percent,
        method=result.method,
        confidence=result.confidence,
        resamples=result.resamples,
        comparable=result.comparable,
        reasons=list(result.reasons),
        warnings=list(result.warnings),
        metrics=[MetricJudgementResponse(**dataclasses.asdict(m)) for m in result.metrics],
    )


@benchmarks_router.get("/benchmarks/cost", response_model=CostResponse)
def estimate_cost(
    benchmark_id: str,
    hourly_price: Annotated[float, Query(gt=0, le=1_000_000)],
    currency: Annotated[str, Query(pattern="^[A-Z]{3}$")],
    deps: Deps,
) -> CostResponse:
    result = deps.estimate_cost.execute(benchmark_id, hourly_price, currency)
    return CostResponse(
        benchmark_id=result.benchmark_id,
        estimate=result.estimate,
        assumptions=list(result.assumptions),
        environment=dict(result.environment),
        **dataclasses.asdict(result.cost),
    )


# Declared before /benchmarks/{benchmark_id} so "compare" is not read as an ID.
@benchmarks_router.get("/benchmarks/compare", response_model=ComparisonResponse)
def compare_benchmarks(a: str, b: str, deps: Deps) -> ComparisonResponse:
    return _comparison(deps.compare_benchmarks.execute(a, b))


@benchmarks_router.get("/benchmarks/{benchmark_id}", response_model=BenchmarkResponse)
def getbenchmark_response(benchmark_id: str, deps: Deps) -> BenchmarkResponse:
    return benchmark_response(deps.benchmark_history.get(benchmark_id))


@benchmarks_router.get("/benchmarks/{benchmark_id}/export", response_model=None)
def exportbenchmark_response(
    benchmark_id: str, deps: Deps, format: Literal["csv", "json"] = "json"
) -> Response | dict[str, object]:
    if format == "csv":
        body = deps.export_benchmark.csv(benchmark_id)
        return Response(
            body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="benchmark-{benchmark_id}.csv"'},
        )
    return deps.export_benchmark.json_document(benchmark_id)


@benchmarks_router.delete("/benchmarks/{benchmark_id}", status_code=204)
def deletebenchmark_response(benchmark_id: str, deps: Deps) -> Response:
    deps.benchmark_history.delete(benchmark_id)
    return Response(status_code=204)
