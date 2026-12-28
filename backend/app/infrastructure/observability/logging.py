import json
import logging
import sys
from datetime import UTC, datetime
from typing import TextIO

from app.application.request_context import request_id_var

# Only these extra fields may appear in logs. Prompts and generated text are never allowed.
ALLOWED_EXTRA = (
    "model_id",
    "revision",
    "prompt_tokens",
    "output_tokens",
    "error_type",
    "ttft_ms",
    "tpot_ms",
    "decode_tps",
    "total_ms",
    "request_id",
    "finish_reason",
    "route",
    "method",
    "status",
    "duration_ms",
    "attempt",
    "api_key_id",
)


class RequestIdFilter(logging.Filter):
    """Attach the current request ID (if any) to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            request_id = request_id_var.get()
            if request_id is not None:
                record.request_id = request_id
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ALLOWED_EXTRA:
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload)


def configure_logging(level: str, stream: TextIO | None = None) -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_inferx", False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stdout)
    handler._inferx = True  # type: ignore[attr-defined]
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    root.addHandler(handler)
    root.setLevel(level.upper())
