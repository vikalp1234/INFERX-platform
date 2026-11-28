from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import RunListResponse, RunResponse
from app.domain.inference.run_record import InferenceRunRecord

runs_router = APIRouter(prefix="/v1")


def _run(record: InferenceRunRecord) -> RunResponse:
    return RunResponse(**asdict(record))


@runs_router.get("/runs", response_model=RunListResponse)
def list_runs(
    deps: Deps,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Literal["completed", "failed", "cancelled"] | None = None,
) -> RunListResponse:
    page = deps.run_history.list(limit, offset, status)
    return RunListResponse(
        items=[_run(r) for r in page.items], total=page.total, limit=limit, offset=offset
    )


@runs_router.get("/runs/{request_id}", response_model=RunResponse)
def get_run(request_id: str, deps: Deps) -> RunResponse:
    return _run(deps.run_history.get(request_id))


@runs_router.delete("/runs/{request_id}", status_code=204)
def delete_run(request_id: str, deps: Deps) -> Response:
    deps.run_history.delete(request_id)
    return Response(status_code=204)
