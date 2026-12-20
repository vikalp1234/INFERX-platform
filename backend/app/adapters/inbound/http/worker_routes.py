"""Routes for standalone benchmark workers.

Internal routes (only mounted in ``remote`` mode, hidden from the OpenAPI document, token
required) let a worker register, claim a task, send heartbeats and report. The public routes
are read-only health. A claim response is the one place a prompt leaves the API; nothing here
logs or echoes it.
"""

import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    WorkerErrorRequest,
    WorkerHeartbeatRequest,
    WorkerHeartbeatResponse,
    WorkerListResponse,
    WorkerRegisterRequest,
    WorkerRegisterResponse,
    WorkerResponse,
)
from app.adapters.inbound.http.worker_auth import WorkerAuth
from app.adapters.worker_messages import decode_record, encode_task
from app.application.dto.worker_view import WorkerInfo, WorkerView
from app.application.services.worker_broker import WorkerBroker
from app.domain.exceptions import InvalidWorkerMessageError, WorkerNotFoundError

internal_router = APIRouter(prefix="/v1/internal/workers", include_in_schema=False)
public_router = APIRouter(prefix="/v1")


def _broker(deps: Deps) -> WorkerBroker:
    if deps.worker_broker is None:
        raise WorkerNotFoundError("worker not found")
    return deps.worker_broker


async def _authed_json(request: Request, _: WorkerAuth) -> Any:
    """The JSON body, read only after the token was accepted (FastAPI reads a Body first)."""
    try:
        return await request.json()
    except ValueError:
        raise InvalidWorkerMessageError("invalid worker message: body") from None


def _view(view: WorkerView) -> WorkerResponse:
    return WorkerResponse(**dataclasses.asdict(view))


@internal_router.post("/register", response_model=WorkerRegisterResponse)
def register(body: WorkerRegisterRequest, deps: Deps, _: WorkerAuth) -> WorkerRegisterResponse:
    info = WorkerInfo(body.name, body.engine, body.engine_version, body.model_id, body.revision)
    view = _broker(deps).register(info)
    return WorkerRegisterResponse(
        worker_id=view.worker_id,
        heartbeat_s=deps.worker_heartbeat_s,
        heartbeat_timeout_s=deps.worker_heartbeat_timeout_s,
        claim_wait_s=deps.worker_claim_wait_s,
    )


@internal_router.post("/{worker_id}/claim", response_model=None)
def claim(worker_id: str, deps: Deps, _: WorkerAuth) -> Response | dict[str, Any]:
    claimed = _broker(deps).claim(worker_id)
    if claimed is None:
        return Response(status_code=204)
    return encode_task(claimed)


@internal_router.post(
    "/{worker_id}/attempts/{attempt_id}/heartbeat", response_model=WorkerHeartbeatResponse
)
def heartbeat(
    worker_id: str,
    attempt_id: str,
    body: WorkerHeartbeatRequest,
    deps: Deps,
    _: WorkerAuth,
) -> WorkerHeartbeatResponse:
    reply = _broker(deps).heartbeat(worker_id, attempt_id, body.completed_runs)
    return WorkerHeartbeatResponse(cancel=reply.cancel)


@internal_router.post("/{worker_id}/attempts/{attempt_id}/result", status_code=204)
def result(
    worker_id: str,
    attempt_id: str,
    deps: Deps,
    body: Annotated[Any, Depends(_authed_json)],  # validated field by field in decode_record
) -> Response:
    broker = _broker(deps)
    task = broker.current_task(worker_id, attempt_id)
    if deps.model_spec is None:
        raise WorkerNotFoundError("worker not found")
    record = decode_record(
        body, task, deps.model_spec, deps.max_output_tokens, uuid.uuid4().hex, datetime.now(UTC)
    )
    broker.submit_result(worker_id, attempt_id, record)
    return Response(status_code=204)


@internal_router.post("/{worker_id}/attempts/{attempt_id}/error", status_code=204)
def error(
    worker_id: str, attempt_id: str, body: WorkerErrorRequest, deps: Deps, _: WorkerAuth
) -> Response:
    _broker(deps).submit_error(worker_id, attempt_id, body.code)
    return Response(status_code=204)


@internal_router.post("/{worker_id}/attempts/{attempt_id}/release", status_code=204)
def release(worker_id: str, attempt_id: str, deps: Deps, _: WorkerAuth) -> Response:
    _broker(deps).release(worker_id, attempt_id)
    return Response(status_code=204)


@internal_router.post("/{worker_id}/drain", status_code=204)
def drain(worker_id: str, deps: Deps, _: WorkerAuth) -> Response:
    _broker(deps).request_drain(worker_id)
    return Response(status_code=204)


@internal_router.post("/{worker_id}/deregister", status_code=204)
def deregister(worker_id: str, deps: Deps, _: WorkerAuth) -> Response:
    _broker(deps).deregister(worker_id)
    return Response(status_code=204)


@public_router.get("/workers", response_model=WorkerListResponse)
def list_workers(deps: Deps) -> WorkerListResponse:
    broker = deps.worker_broker
    return WorkerListResponse(
        items=[] if broker is None else [_view(v) for v in broker.list_workers()]
    )


@public_router.get("/workers/{worker_id}", response_model=WorkerResponse)
def get_worker(worker_id: str, deps: Deps) -> WorkerResponse:
    return _view(_broker(deps).get_worker(worker_id))
