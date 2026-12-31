"""Pure ASGI: with authentication on, a request needs a valid API key before it is routed.

Deny by default: only ``/health`` and the worker routes (which have their own token) are open,
so a route added later is protected without doing anything. The body of a refused request is
never read, and neither the key nor the reason for a refusal is logged or returned.
"""

import math

import anyio.to_thread
from starlette.types import ASGIApp, Receive, Scope, Send

from app.adapters.inbound.http.errors import describe_error, error_response
from app.adapters.inbound.http.request_id import new_request_id
from app.application.ports.outbound.metrics import MetricsPort
from app.application.services.rate_limiter import TokenBucketLimiter
from app.application.use_cases.authenticate_api_key import AuthenticateApiKey
from app.domain.exceptions import InferxError, RateLimitedError, UnauthorizedApiKeyError

OPEN_PATH = "/health"
WORKER_PREFIX = "/v1/internal/workers/"
_POLICY_VIOLATION = 1008


class ApiKeyMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        authenticate: AuthenticateApiKey,
        limiter: TokenBucketLimiter,
        metrics: MetricsPort,
    ) -> None:
        self.app = app
        self.authenticate = authenticate
        self.limiter = limiter
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # there are no websocket routes; one must not slip in open
            await send({"type": "websocket.close", "code": _POLICY_VIOLATION})
            return
        path = scope.get("path", "")
        if path == OPEN_PATH or path.startswith(WORKER_PREFIX):
            await self.app(scope, receive, send)
            return
        try:
            key_id = await anyio.to_thread.run_sync(self.authenticate.execute, _bearer(scope))
            # Set before the limiter, so the log of a limited request says which key it was.
            scope.setdefault("state", {})["api_key_id"] = key_id
            wait = self.limiter.acquire(key_id)
            if wait:
                raise RateLimitedError(wait)
        except InferxError as exc:
            await self._refuse(exc, scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _refuse(self, exc: InferxError, scope: Scope, receive: Receive, send: Send) -> None:
        status, code, message = describe_error(exc)
        headers = {}
        if isinstance(exc, UnauthorizedApiKeyError):
            self.metrics.increment("api_key_auth_failures_total")
            headers["WWW-Authenticate"] = "Bearer"
        elif isinstance(exc, RateLimitedError):
            headers["Retry-After"] = str(math.ceil(exc.retry_after_s))
        state = scope.setdefault("state", {})
        state["error_code"] = code
        request_id = state.get("request_id") or new_request_id()
        response = error_response(status, code, message, request_id, headers)
        await response(scope, receive, send)


def _bearer(scope: Scope) -> str:
    """The presented key, or an empty string (which is refused like any other wrong key)."""
    header = dict(scope["headers"]).get(b"authorization", b"").decode("latin-1")
    scheme, _, given = header.partition(" ")
    return given.strip() if scheme.lower() == "bearer" else ""
