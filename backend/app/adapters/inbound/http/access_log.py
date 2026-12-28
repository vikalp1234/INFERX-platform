"""Pure ASGI access log: one metrics update and one log line per HTTP request.

Only closed or templated values leave this module: the route is the matched path *template*
(``/v1/runs/{request_id}``) or the literal ``unmatched``, never the raw path or query string; the
method is one of a fixed set. A request is timed from its first byte in to the end of its
response body, so a stream is measured to its end. A request whose client disconnects before the
response completed is counted with ``status_class="aborted"`` and is not a failure event.
"""

import logging
import time
from datetime import UTC, datetime

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.application.dto.observability import FailureEvent
from app.application.ports.outbound.metrics import MetricsPort

logger = logging.getLogger("app.access")

UNMATCHED = "unmatched"
_NS_PER_MS = 1_000_000


def _status_class(status: int) -> str:
    return f"{status // 100}xx"


class AccessLogMiddleware:
    def __init__(self, app: ASGIApp, metrics: MetricsPort) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter_ns()
        status: int | None = None
        completed = False
        disconnected = False
        failed = False

        async def watching_receive() -> Message:
            nonlocal disconnected
            message = await receive()
            if message["type"] == "http.disconnect" and not completed:
                disconnected = True
            return message

        async def watching_send(message: Message) -> None:
            nonlocal status, completed
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                completed = True
            await send(message)

        try:
            await self.app(scope, watching_receive, watching_send)
        except Exception:
            failed = True
            raise
        finally:
            self._finish(scope, started, status, completed, disconnected, failed)

    def _finish(
        self,
        scope: Scope,
        started: int,
        status: int | None,
        completed: bool,
        disconnected: bool,
        failed: bool,
    ) -> None:
        try:
            duration_ms = (time.perf_counter_ns() - started) / _NS_PER_MS
            route = getattr(scope.get("route"), "path", None) or UNMATCHED
            method = scope.get("method", "")
            state = scope.get("state") or {}
            error_code = state.get("error_code")
            if failed:
                status, error_code = 500, error_code or "internal_error"
            aborted = not failed and (disconnected or not completed)
            shown = status if status is not None else 0
            status_class = "aborted" if aborted else _status_class(shown)
            self.metrics.increment(
                "http_requests_total",
                {"route": route, "method": method, "status_class": status_class},
            )
            self.metrics.observe("http_request_duration_ms", duration_ms, {"route": route})
            request_id = state.get("request_id") or ""
            if not aborted and (shown >= 400 or error_code):
                self.metrics.record_event(
                    FailureEvent(
                        time=datetime.now(UTC),
                        request_id=request_id,
                        route=route,
                        method=method,
                        status=shown,
                        error_code=error_code,
                        duration_ms=duration_ms,
                    )
                )
            level = logging.WARNING if shown >= 500 else logging.INFO
            logger.log(
                level,
                "http_request",
                extra={
                    "route": route,
                    "method": method if method.isalpha() and len(method) <= 16 else "other",
                    "status": shown,
                    "duration_ms": round(duration_ms, 3),
                    "request_id": request_id,
                    **({"api_key_id": state["api_key_id"]} if "api_key_id" in state else {}),
                },
            )
        except Exception as exc:  # observability must never break a request
            logger.error("access_log_failed", extra={"error_type": type(exc).__name__})
