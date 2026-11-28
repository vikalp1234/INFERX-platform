"""Typed request/response schemas (pydantic lives only in the adapter layer)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.inference.generation import GenerationConfig


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TokenizeRequest(_Request):
    prompt: str


class TokenizeResponse(BaseModel):
    request_id: str
    token_count: int
    token_ids: list[int]


class GenerateRequest(_Request):
    prompt: str
    max_new_tokens: int = 64
    temperature: float = 0.0
    top_k: int | None = None
    top_p: float | None = None
    repetition_penalty: float = 1.0
    seed: int | None = None

    def to_config(self) -> GenerationConfig:
        return GenerationConfig(
            max_new_tokens=self.max_new_tokens,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
            repetition_penalty=self.repetition_penalty,
            seed=self.seed,
        )


class GenerateResponse(BaseModel):
    request_id: str
    text: str
    finish_reason: str | None
    prompt_tokens: int
    output_tokens: int
    metrics: dict[str, Any]


class ModelStatusResponse(BaseModel):
    loaded: bool
    state: str
    model_id: str
    revision: str
    control_enabled: bool


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class RunResponse(BaseModel):
    request_id: str
    created_at: datetime
    kind: str
    model_id: str
    revision: str
    status: str
    finish_reason: str | None
    error_code: str | None
    prompt_tokens: int | None
    output_tokens: int | None
    config: dict[str, Any]
    token_offsets_ns: list[int]
    ttft_ms: float | None
    tpot_ms: float | None
    decode_tps: float | None
    total_ms: float | None
    environment: dict[str, str]
    source: str


class RunListResponse(BaseModel):
    items: list[RunResponse]
    total: int
    limit: int
    offset: int
