"""A persisted inference run. Never holds prompt text, generated text or token ids."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class InferenceRunRecord:
    request_id: str
    created_at: datetime  # timezone-aware UTC
    kind: Literal["generate", "stream"]
    model_id: str
    revision: str
    status: Literal["completed", "failed", "cancelled"]
    finish_reason: str | None
    error_code: str | None
    prompt_tokens: int | None
    output_tokens: int | None
    config: Mapping[str, object]
    token_offsets_ns: tuple[int, ...]  # per-token stamps, ns after request start
    ttft_ms: float | None
    tpot_ms: float | None
    decode_tps: float | None
    total_ms: float | None
    environment: Mapping[str, str]
    source: Literal["live"] = "live"
