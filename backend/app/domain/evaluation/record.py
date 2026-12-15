"""Evaluation records. Only scores, counts, timings, failure codes and hashes: never any text.

Protocol ``inferx-eval-1``. Aggregates are derived on read from the per-item results and are
always computed over *scored* items, with the failure count beside them.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.domain.benchmarks.statistics import PercentileResult, percentile_results
from app.domain.evaluation.dataset import DatasetProvenance

PROTOCOL_VERSION = "inferx-eval-1"

PROTOCOL_LIMITATIONS: tuple[str, ...] = (
    "A score is this evaluator on this dataset with this configuration and nothing more; it is "
    "not a general quality claim.",
    "Evaluators are lexical and deterministic; none understands meaning.",
    "Items run once each, sequentially; latencies are single observations, not benchmark "
    "statistics.",
    "Dataset text and generated text are never stored; only scores, counts, timings, failure "
    "codes and hashes are.",
    "Re-running needs the same dataset file (check its SHA-256) and the same configuration; "
    "output can still differ across hardware even with a seed.",
    "The dataset licence is what the supplier stated; INFERX does not verify it.",
)

ItemStatus = Literal["scored", "failed"]
EvaluationStatus = Literal["completed", "failed", "cancelled"]


@dataclass(frozen=True)
class ItemResult:
    index: int
    status: ItemStatus
    score: float | None
    failure_code: str | None
    prompt_tokens: int | None
    output_tokens: int | None
    ttft_ms: float | None
    total_ms: float | None
    output_sha256: str | None

    def __post_init__(self) -> None:
        if self.status == "scored":
            if self.score is None or not 0.0 <= self.score <= 1.0 or self.failure_code is not None:
                raise ValueError("a scored item needs a score in [0, 1] and no failure code")
        elif self.status == "failed":
            if self.score is not None or not self.failure_code:
                raise ValueError("a failed item needs a failure code and no score")
        else:
            raise ValueError("item status must be 'scored' or 'failed'")


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


@dataclass(frozen=True)
class EvaluationSummary:
    n_items: int  # items in the dataset
    n_scored: int
    n_failed: int
    n_not_run: int  # dataset items never attempted (cancelled or failed run)
    score_mean: float | None
    pass_rate: float | None  # share of scored items scoring exactly 1.0
    ttft_ms: dict[str, PercentileResult]
    total_ms: dict[str, PercentileResult]
    ttft_ms_mean: float | None
    total_ms_mean: float | None
    complete: bool


@dataclass(frozen=True)
class EvaluationRecord:
    evaluation_id: str
    created_at: datetime
    label: str | None
    status: EvaluationStatus
    error_code: str | None
    model_id: str
    revision: str
    evaluator_name: str
    evaluator_version: str
    dataset: DatasetProvenance
    config: Mapping[str, object]
    items: tuple[ItemResult, ...]
    environment: Mapping[str, str]
    limitations: tuple[str, ...]
    protocol_version: str

    @property
    def summary(self) -> EvaluationSummary:
        scored = [i for i in self.items if i.status == "scored"]
        scores = [i.score for i in scored if i.score is not None]
        ttft = [i.ttft_ms for i in scored if i.ttft_ms is not None]
        total = [i.total_ms for i in scored if i.total_ms is not None]
        return EvaluationSummary(
            n_items=self.dataset.item_count,
            n_scored=len(scored),
            n_failed=len(self.items) - len(scored),
            n_not_run=self.dataset.item_count - len(self.items),
            score_mean=_mean(scores),
            pass_rate=(sum(1 for s in scores if s == 1.0) / len(scores)) if scores else None,
            ttft_ms=percentile_results(ttft),
            total_ms=percentile_results(total),
            ttft_ms_mean=_mean(ttft),
            total_ms_mean=_mean(total),
            complete=self.status == "completed" and len(self.items) == self.dataset.item_count,
        )
