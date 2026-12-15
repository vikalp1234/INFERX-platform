import dataclasses
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    DatasetProvenanceResponse,
    EvaluationComparisonResponse,
    EvaluationItemResponse,
    EvaluationJobListResponse,
    EvaluationJobResponse,
    EvaluationListResponse,
    EvaluationMetricComparisonResponse,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationSummaryResponse,
    EvaluatorListResponse,
    EvaluatorResponse,
    PercentileResponse,
    SampleDatasetListResponse,
    SampleDatasetResponse,
)
from app.application.dto.evaluation_job import EvaluationJobView
from app.application.use_cases.compare_evaluations import EvaluationComparison
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from app.domain.evaluation.dataset import Dataset, parse_jsonl
from app.domain.evaluation.evaluators import EVALUATORS
from app.domain.evaluation.record import EvaluationRecord
from app.domain.evaluation.samples import load_sample, sample_ids
from app.domain.exceptions import InvalidEvaluationError

evaluations_router = APIRouter(prefix="/v1")


def _job(view: EvaluationJobView) -> EvaluationJobResponse:
    return EvaluationJobResponse(**dataclasses.asdict(view))


def evaluation_response(record: EvaluationRecord) -> EvaluationResponse:
    s = record.summary
    return EvaluationResponse(
        evaluation_id=record.evaluation_id,
        created_at=record.created_at,
        label=record.label,
        status=record.status,
        error_code=record.error_code,
        model_id=record.model_id,
        revision=record.revision,
        evaluator_name=record.evaluator_name,
        evaluator_version=record.evaluator_version,
        dataset=DatasetProvenanceResponse(**dataclasses.asdict(record.dataset)),
        config=dict(record.config),
        items=[EvaluationItemResponse(**dataclasses.asdict(i)) for i in record.items],
        summary=EvaluationSummaryResponse(
            n_items=s.n_items,
            n_scored=s.n_scored,
            n_failed=s.n_failed,
            n_not_run=s.n_not_run,
            score_mean=s.score_mean,
            pass_rate=s.pass_rate,
            ttft_ms={k: PercentileResponse(**dataclasses.asdict(v)) for k, v in s.ttft_ms.items()},
            total_ms={
                k: PercentileResponse(**dataclasses.asdict(v)) for k, v in s.total_ms.items()
            },
            ttft_ms_mean=s.ttft_ms_mean,
            total_ms_mean=s.total_ms_mean,
            complete=s.complete,
            percentile_method=PERCENTILE_METHOD,
        ),
        environment=dict(record.environment),
        limitations=list(record.limitations),
        protocol_version=record.protocol_version,
    )


def _comparison(c: EvaluationComparison) -> EvaluationComparisonResponse:
    return EvaluationComparisonResponse(
        a=c.a,
        b=c.b,
        metrics=[EvaluationMetricComparisonResponse(**dataclasses.asdict(m)) for m in c.metrics],
        warnings=list(c.warnings),
    )


def _dataset(body: EvaluationRequest, deps: Deps) -> Dataset:
    if body.sample_dataset is not None:
        return load_sample(body.sample_dataset)
    if body.dataset is None or body.provenance is None:  # the schema already guarantees both
        raise InvalidEvaluationError("dataset and provenance are required")
    limits = deps.evaluation_limits
    return parse_jsonl(
        body.dataset,
        name=body.provenance.name,
        source=body.provenance.source,
        licence=body.provenance.licence,
        max_items=limits.max_items,
        max_bytes=limits.max_dataset_bytes,
        max_chars=limits.max_item_chars,
    )


# The jobs, evaluators, samples and compare routes are declared before /evaluations/{id}.
@evaluations_router.post("/evaluations/jobs", response_model=EvaluationJobResponse, status_code=202)
def start_job(body: EvaluationRequest, deps: Deps) -> EvaluationJobResponse:
    view = deps.evaluation_jobs.start(
        _dataset(body, deps), body.evaluator, body.to_config(), body.label
    )
    return _job(view)


@evaluations_router.get("/evaluations/jobs", response_model=EvaluationJobListResponse)
def list_jobs(deps: Deps) -> EvaluationJobListResponse:
    return EvaluationJobListResponse(items=[_job(v) for v in deps.evaluation_jobs.list()])


@evaluations_router.get("/evaluations/jobs/{job_id}", response_model=EvaluationJobResponse)
def get_job(job_id: str, deps: Deps) -> EvaluationJobResponse:
    return _job(deps.evaluation_jobs.get(job_id))


@evaluations_router.post("/evaluations/jobs/{job_id}/cancel", response_model=EvaluationJobResponse)
def cancel_job(job_id: str, deps: Deps) -> EvaluationJobResponse:
    return _job(deps.evaluation_jobs.cancel(job_id))


@evaluations_router.get("/evaluators", response_model=EvaluatorListResponse)
def list_evaluators() -> EvaluatorListResponse:
    return EvaluatorListResponse(
        items=[
            EvaluatorResponse(name=e.name, version=e.version, limitations=e.limitations)
            for e in EVALUATORS.values()
        ]
    )


@evaluations_router.get("/evaluations/samples", response_model=SampleDatasetListResponse)
def list_samples() -> SampleDatasetListResponse:
    items = []
    for sample_id in sample_ids():
        p = load_sample(sample_id).provenance
        items.append(
            SampleDatasetResponse(
                id=sample_id,
                name=p.name,
                item_count=p.item_count,
                sha256=p.sha256,
                source=p.source,
                licence=p.licence,
            )
        )
    return SampleDatasetListResponse(items=items)


@evaluations_router.get("/evaluations/compare", response_model=EvaluationComparisonResponse)
def compare_evaluations(a: str, b: str, deps: Deps) -> EvaluationComparisonResponse:
    return _comparison(deps.compare_evaluations.execute(a, b))


@evaluations_router.get("/evaluations", response_model=EvaluationListResponse)
def list_evaluations(
    deps: Deps,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EvaluationListResponse:
    records, total = deps.evaluation_history.list(limit, offset)
    return EvaluationListResponse(
        items=[evaluation_response(r) for r in records], total=total, limit=limit, offset=offset
    )


@evaluations_router.get("/evaluations/{evaluation_id}", response_model=EvaluationResponse)
def get_evaluation(evaluation_id: str, deps: Deps) -> EvaluationResponse:
    return evaluation_response(deps.evaluation_history.get(evaluation_id))


@evaluations_router.get("/evaluations/{evaluation_id}/export", response_model=None)
def export_evaluation(
    evaluation_id: str, deps: Deps, format: Literal["json", "md"] = "json"
) -> Response:
    out = deps.export_evaluation.execute(evaluation_id, format)
    return Response(
        out.content,
        media_type=f"{out.content_type}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{out.filename}"'},
    )
