"""A precision matrix as stored and returned: numbers, codes and IDs only.

No prompt, generated text or output token ids ever appear here; ``agreement`` holds the numbers
computed from them during the run.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from app.domain.benchmarks.agreement import OutputAgreement

MatrixStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
VariantStatus = Literal["pending", "running", "completed", "failed", "cancelled", "skipped"]
ACTIVE_MATRIX_STATUSES: tuple[MatrixStatus, ...] = ("queued", "running")


@dataclass(frozen=True)
class VariantResult:
    precision: str
    status: VariantStatus
    resolved_dtype: str | None
    benchmark_id: str | None
    error_code: str | None
    agreement: OutputAgreement | None  # None for the reference and for a variant without output
    deterministic: bool | None  # did every measured run produce the same output ids


@dataclass(frozen=True)
class MatrixRecord:
    matrix_id: str
    status: MatrixStatus
    created_at: datetime
    finished_at: datetime | None
    error_code: str | None
    prompt_sha256: str
    prompt_chars: int
    config: Mapping[str, object]
    variants: tuple[VariantResult, ...]


def settled(record: MatrixRecord) -> MatrixRecord:
    """A matrix that is no longer active cannot have a variant still running or pending.

    A restart marks the matrix ``failed`` / ``interrupted`` but cannot know which variant was
    in flight, so on read the one that was running reads ``failed`` and the rest ``skipped``.
    """
    if record.status in ACTIVE_MATRIX_STATUSES:
        return record
    variants = tuple(
        replace(v, status="failed", error_code=v.error_code or "interrupted")
        if v.status == "running"
        else replace(v, status="skipped")
        if v.status == "pending"
        else v
        for v in record.variants
    )
    return replace(record, variants=variants)
