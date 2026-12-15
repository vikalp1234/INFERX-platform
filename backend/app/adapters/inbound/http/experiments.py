"""Experiments, experiment runs, results and reports. Thin: mapping only.

No route accepts or returns prompt text except ``POST /experiments`` (repeat: hashed and
discarded) and ``POST /experiments/{id}/runs`` (repeat: verified against the hash).
"""

import dataclasses
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.adapters.inbound.http.benchmarks import benchmark_response
from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    ExperimentListResponse,
    ExperimentPointResponse,
    ExperimentRequest,
    ExperimentResponse,
    ExperimentResultsResponse,
    ExperimentRunListResponse,
    ExperimentRunRequest,
    ExperimentRunResponse,
    KvCacheEstimateResponse,
)
from app.application.services.report_renderer import render_html, render_markdown
from app.application.use_cases.get_experiment_results import ExperimentResults, PointResult
from app.domain.experiments.experiment import Experiment, ExperimentRun

experiments_router = APIRouter(prefix="/v1")


def _experiment(e: Experiment) -> ExperimentResponse:
    return ExperimentResponse(
        **{
            **dataclasses.asdict(e),
            "config": dict(e.config),
            "sweep_targets": None if e.sweep_targets is None else list(e.sweep_targets),
        }
    )


def _run(r: ExperimentRun) -> ExperimentRunResponse:
    return ExperimentRunResponse(**dataclasses.asdict(r))


def _point(p: PointResult) -> ExperimentPointResponse:
    return ExperimentPointResponse(
        point_index=p.point_index,
        label=p.label,
        target_prompt_tokens=p.target_prompt_tokens,
        early_stop_runs=p.early_stop_runs,
        kv_cache_estimate=(
            None
            if p.kv_cache_estimate_bytes is None
            else KvCacheEstimateResponse(bytes=p.kv_cache_estimate_bytes)
        ),
        benchmark=benchmark_response(p.record),
    )


def _results(r: ExperimentResults) -> ExperimentResultsResponse:
    return ExperimentResultsResponse(
        experiment=_experiment(r.experiment),
        run=_run(r.run),
        points=[_point(p) for p in r.points],
        warnings=list(r.warnings),
        percentile_method=r.percentile_method,
    )


@experiments_router.post("/experiments", response_model=ExperimentResponse, status_code=201)
def create_experiment(body: ExperimentRequest, deps: Deps) -> ExperimentResponse:
    return _experiment(
        deps.experiment_catalog.create(
            body.name,
            body.question,
            body.kind,
            body.warmup_runs,
            body.measured_runs,
            body.to_config(),
            body.prompt,
            body.sweep_targets,
        )
    )


@experiments_router.get("/experiments", response_model=ExperimentListResponse)
def list_experiments(
    deps: Deps,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExperimentListResponse:
    items, total = deps.experiment_catalog.list(limit, offset)
    return ExperimentListResponse(
        items=[_experiment(e) for e in items], total=total, limit=limit, offset=offset
    )


@experiments_router.get("/experiments/{experiment_id}", response_model=ExperimentResponse)
def get_experiment(experiment_id: str, deps: Deps) -> ExperimentResponse:
    return _experiment(deps.experiment_catalog.get(experiment_id))


@experiments_router.delete("/experiments/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: str, deps: Deps) -> Response:
    deps.experiment_catalog.delete(experiment_id)
    return Response(status_code=204)


@experiments_router.post(
    "/experiments/{experiment_id}/runs", response_model=ExperimentRunResponse, status_code=202
)
def start_run(experiment_id: str, body: ExperimentRunRequest, deps: Deps) -> ExperimentRunResponse:
    return _run(deps.experiment_runs.start(experiment_id, body.prompt))


@experiments_router.get(
    "/experiments/{experiment_id}/runs", response_model=ExperimentRunListResponse
)
def list_runs(experiment_id: str, deps: Deps) -> ExperimentRunListResponse:
    return ExperimentRunListResponse(
        items=[_run(r) for r in deps.experiment_runs.list(experiment_id)]
    )


@experiments_router.get("/experiment-runs", response_model=ExperimentRunListResponse)
def list_active_runs(
    status: Annotated[Literal["running"], Query()], deps: Deps
) -> ExperimentRunListResponse:
    return ExperimentRunListResponse(items=[_run(r) for r in deps.experiment_runs.list_active()])


@experiments_router.get("/experiment-runs/{run_id}", response_model=ExperimentRunResponse)
def get_run(run_id: str, deps: Deps) -> ExperimentRunResponse:
    return _run(deps.experiment_runs.get(run_id))


@experiments_router.post("/experiment-runs/{run_id}/cancel", response_model=ExperimentRunResponse)
def cancel_run(run_id: str, deps: Deps) -> ExperimentRunResponse:
    return _run(deps.experiment_runs.cancel(run_id))


@experiments_router.get(
    "/experiments/{experiment_id}/results", response_model=ExperimentResultsResponse
)
def get_results(
    experiment_id: str, deps: Deps, run_id: str | None = None
) -> ExperimentResultsResponse:
    return _results(deps.get_experiment_results.execute(experiment_id, run_id))


@experiments_router.get("/experiments/{experiment_id}/report", response_model=None)
def get_report(
    experiment_id: str,
    deps: Deps,
    format: Literal["md", "html"] = "md",
    run_id: str | None = None,
) -> Response:
    results = deps.get_experiment_results.execute(experiment_id, run_id)
    headers = {
        "Content-Disposition": f'attachment; filename="experiment-{experiment_id}.{format}"',
        "X-Content-Type-Options": "nosniff",
    }
    if format == "html":
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        return Response(
            render_html(results), media_type="text/html; charset=utf-8", headers=headers
        )
    return Response(
        render_markdown(results), media_type="text/markdown; charset=utf-8", headers=headers
    )
