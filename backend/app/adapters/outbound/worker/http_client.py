"""The worker's client for the API's internal worker routes (standard library only).

Errors are fixed messages: the token and the API URL are never put in an exception.
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.adapters.worker_messages import decode_task
from app.application.dto.worker_view import WorkerInfo
from app.application.services.worker_broker import ClaimedTask
from app.domain.exceptions import (
    InvalidWorkerMessageError,
    ModelMismatchError,
    OverloadedError,
    StaleAttemptError,
    WorkerNotFoundError,
)

_PREFIX = "/v1/internal/workers"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would carry the bearer token to another host (or to http)."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class ApiUnreachableError(Exception):
    """The API did not answer, or answered with a server error."""


class UnauthorizedError(Exception):
    """The API did not accept the worker token."""


@dataclass(frozen=True)
class RegisterReply:
    worker_id: str
    heartbeat_s: float
    heartbeat_timeout_s: float
    claim_wait_s: float


class WorkerApiClient:
    def __init__(self, base_url: str, token: str, timeout_s: float = 10.0) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("worker API URL must be an http or https URL")
        self._base = base_url.rstrip("/")
        self._token = token
        self._timeout_s = timeout_s
        self._opener = urllib.request.build_opener(_NoRedirect)

    def register(self, info: WorkerInfo) -> RegisterReply:
        body = {
            "name": info.name,
            "engine": info.engine,
            "engine_version": info.engine_version,
            "model_id": info.model_id,
            "revision": info.revision,
        }
        data = self._call("/register", body) or {}
        return RegisterReply(
            worker_id=str(data["worker_id"]),
            heartbeat_s=float(data["heartbeat_s"]),
            heartbeat_timeout_s=float(data["heartbeat_timeout_s"]),
            claim_wait_s=float(data["claim_wait_s"]),
        )

    def claim(self, worker_id: str, wait_s: float = 10.0) -> ClaimedTask | None:
        data = self._call(f"/{worker_id}/claim", {}, timeout_s=wait_s + 5.0)
        return None if data is None else decode_task(data)

    def heartbeat(self, worker_id: str, attempt_id: str, completed_runs: int) -> bool:
        path = f"/{worker_id}/attempts/{attempt_id}/heartbeat"
        data = self._call(path, {"completed_runs": completed_runs}) or {}
        return bool(data.get("cancel"))

    def result(self, worker_id: str, attempt_id: str, record: dict[str, Any]) -> None:
        self._call(f"/{worker_id}/attempts/{attempt_id}/result", record)

    def error(self, worker_id: str, attempt_id: str, code: str) -> None:
        self._call(f"/{worker_id}/attempts/{attempt_id}/error", {"code": code})

    def release(self, worker_id: str, attempt_id: str) -> None:
        self._call(f"/{worker_id}/attempts/{attempt_id}/release", {})

    def drain(self, worker_id: str) -> None:
        self._call(f"/{worker_id}/drain", {})

    def deregister(self, worker_id: str) -> None:
        self._call(f"/{worker_id}/deregister", {})

    def _call(
        self, path: str, body: dict[str, Any], timeout_s: float | None = None
    ) -> dict[str, Any] | None:
        request = urllib.request.Request(  # noqa: S310 - scheme checked in __init__
            f"{self._base}{_PREFIX}{path}",
            data=json.dumps(body).encode(),
            method="POST",
            headers={
                "content-type": "application/json",
                "authorization": f"Bearer {self._token}",
            },
        )
        try:
            with self._opener.open(request, timeout=timeout_s or self._timeout_s) as reply:
                raw = reply.read()
                status = reply.status
        except urllib.error.HTTPError as exc:
            raise self._error_for(exc.code, exc.read()) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise ApiUnreachableError("benchmark API unreachable") from None
        if status == 204 or not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            raise ApiUnreachableError("benchmark API sent an unreadable reply") from None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _error_for(status: int, raw: bytes) -> Exception:
        try:
            code = json.loads(raw)["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = ""
        if status == 401:
            return UnauthorizedError("worker token not accepted")
        if status == 404 and code == "worker_not_found":
            return WorkerNotFoundError("worker not found")
        if status == 409 and code == "stale_attempt":
            return StaleAttemptError("attempt is no longer current")
        if status == 409 and code == "model_mismatch":
            return ModelMismatchError("model or revision differs from the API's")
        if status == 422:
            return InvalidWorkerMessageError("the API rejected the message")
        if status == 429:
            return OverloadedError("the API has too many workers")
        return ApiUnreachableError("benchmark API error")
