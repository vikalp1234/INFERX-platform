import dataclasses

from fastapi import APIRouter, Response

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    AgreementResponse,
    MatrixListResponse,
    MatrixRequest,
    MatrixResponse,
    MatrixVariantResponse,
    MetricJudgementResponse,
)
from app.application.dto.matrix import MatrixRecord
from app.application.use_cases.read_matrix import MatrixReport

benchmark_matrix_router = APIRouter(prefix="/v1")


def _matrix(record: MatrixRecord, report: MatrixReport | None = None) -> MatrixResponse:
    variants = []
    for v in record.variants:
        judged = None if report is None else report.speed.get(v.precision)
        variants.append(
            MatrixVariantResponse(
                precision=v.precision,
                status=v.status,
                resolved_dtype=v.resolved_dtype,
                benchmark_id=v.benchmark_id,
                error_code=v.error_code,
                agreement=None
                if v.agreement is None
                else AgreementResponse(**dataclasses.asdict(v.agreement)),
                deterministic=v.deterministic,
                speed=None
                if judged is None
                else [MetricJudgementResponse(**dataclasses.asdict(m)) for m in judged],
                medians=None
                if report is None or v.precision not in report.medians
                else dict(report.medians[v.precision]),
                lengths_differ=None if report is None else report.lengths_differ.get(v.precision),
            )
        )
    return MatrixResponse(
        matrix_id=record.matrix_id,
        status=record.status,
        created_at=record.created_at,
        finished_at=record.finished_at,
        error_code=record.error_code,
        prompt_sha256=record.prompt_sha256,
        prompt_chars=record.prompt_chars,
        config=dict(record.config),
        variants=variants,
    )


# Declared before /benchmarks/{benchmark_id} (see app_factory) so "matrix" is not read as an ID.
@benchmark_matrix_router.post("/benchmarks/matrix", response_model=MatrixResponse, status_code=202)
def start_matrix(body: MatrixRequest, deps: Deps) -> MatrixResponse:
    record = deps.precision_matrices.start(
        body.prompt,
        body.to_config(),
        body.warmup_runs,
        body.measured_runs,
        body.label,
        body.precisions,
    )
    return _matrix(record)


@benchmark_matrix_router.get("/benchmarks/matrix", response_model=MatrixListResponse)
def list_matrices(deps: Deps) -> MatrixListResponse:
    return MatrixListResponse(items=[_matrix(m) for m in deps.precision_matrices.list()])


@benchmark_matrix_router.get("/benchmarks/matrix/{matrix_id}", response_model=MatrixResponse)
def get_matrix(matrix_id: str, deps: Deps) -> MatrixResponse:
    report = deps.read_matrix.report(deps.precision_matrices.get(matrix_id))
    return _matrix(report.record, report)


@benchmark_matrix_router.post(
    "/benchmarks/matrix/{matrix_id}/cancel", response_model=MatrixResponse
)
def cancel_matrix(matrix_id: str, deps: Deps) -> MatrixResponse:
    return _matrix(deps.precision_matrices.cancel(matrix_id))


@benchmark_matrix_router.delete("/benchmarks/matrix/{matrix_id}", status_code=204)
def delete_matrix(matrix_id: str, deps: Deps) -> Response:
    deps.precision_matrices.delete(matrix_id)
    return Response(status_code=204)
