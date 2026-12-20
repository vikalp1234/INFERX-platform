"""The shared worker token. Compared by digest in constant time; never logged or echoed."""

import hashlib
import hmac
from typing import Annotated

from fastapi import Depends, Request

from app.adapters.inbound.http.dependencies import Deps
from app.domain.exceptions import UnauthorizedWorkerError


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def require_worker_token(request: Request, deps: Deps) -> None:
    expected = deps.worker_token
    header = request.headers.get("authorization", "")
    scheme, _, given = header.partition(" ")
    accepted = (
        expected is not None
        and scheme.lower() == "bearer"
        and hmac.compare_digest(_digest(given), _digest(expected.get_secret_value()))
    )
    if not accepted:
        metrics = request.app.state.container.metrics
        metrics.increment("worker_auth_failures_total")
        raise UnauthorizedWorkerError("worker token missing or not accepted")


WorkerAuth = Annotated[None, Depends(require_worker_token)]
