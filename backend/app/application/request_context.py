"""Per-request context shared across layers (stdlib only)."""

import uuid
from contextvars import ContextVar

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def current_request_id() -> str:
    """The HTTP request ID if one is in scope, else a fresh one (e.g. CLI runs)."""
    return request_id_var.get() or uuid.uuid4().hex
