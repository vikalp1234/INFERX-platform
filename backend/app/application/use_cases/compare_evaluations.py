"""Compare two evaluations: quality (score) beside latency, by mean, with explicit warnings.

Refuses, with a fixed reason, unless both evaluations are complete, ran the same dataset (by
SHA-256) and the same evaluator version. Reports means and deltas only; it never claims
statistical significance.
"""

from dataclasses import dataclass

from app.application.ports.outbound.evaluation_repository import EvaluationRepository
from app.domain.evaluation.record import EvaluationRecord
from app.domain.exceptions import EvaluationNotFoundError, NotComparableError


@dataclass(frozen=True)
class EvaluationMetricComparison:
    metric: str
    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    delta: float | None  # mean_b - mean_a
    delta_percent: float | None  # delta / mean_a * 100; None when mean_a is None or 0


@dataclass(frozen=True)
class EvaluationComparison:
    a: str
    b: str
    metrics: tuple[EvaluationMetricComparison, ...]
    warnings: tuple[str, ...]


def _refuse_if_not_comparable(a: EvaluationRecord, b: EvaluationRecord) -> None:
    if a.dataset.sha256 != b.dataset.sha256:
        raise NotComparableError("datasets differ")
    if a.evaluator_name != b.evaluator_name:
        raise NotComparableError("evaluators differ")
    if a.evaluator_version != b.evaluator_version:
        raise NotComparableError("evaluator versions differ")
    if not (a.summary.complete and b.summary.complete):
        raise NotComparableError("an evaluation is incomplete")


def _warnings(a: EvaluationRecord, b: EvaluationRecord) -> tuple[str, ...]:
    checks = (
        (a.model_id != b.model_id, "model differs between the two evaluations"),
        (a.revision != b.revision, "model revision differs between the two evaluations"),
        (dict(a.config) != dict(b.config), "generation config differs"),
        (dict(a.environment) != dict(b.environment), "environment differs"),
        (
            "engine" in a.environment
            and "engine" in b.environment
            and a.environment["engine"] != b.environment["engine"],
            "engine differs between the two evaluations",
        ),
        (a.protocol_version != b.protocol_version, "protocol version differs"),
        (a.summary.n_failed > 0, f"{a.summary.n_failed} items failed in A"),
        (b.summary.n_failed > 0, f"{b.summary.n_failed} items failed in B"),
    )
    return tuple(message for condition, message in checks if condition)


def _metric(
    name: str, a: float | None, b: float | None, n_a: int, n_b: int
) -> EvaluationMetricComparison:
    delta = None if a is None or b is None else b - a
    percent = None if delta is None or not a else delta / a * 100
    return EvaluationMetricComparison(name, n_a, n_b, a, b, delta, percent)


class CompareEvaluations:
    def __init__(self, repository: EvaluationRepository) -> None:
        self._repository = repository

    def execute(self, a_id: str, b_id: str) -> EvaluationComparison:
        a, b = self._get(a_id), self._get(b_id)
        _refuse_if_not_comparable(a, b)
        sa, sb = a.summary, b.summary
        metrics = (
            _metric("score", sa.score_mean, sb.score_mean, sa.n_scored, sb.n_scored),
            _metric("pass_rate", sa.pass_rate, sb.pass_rate, sa.n_scored, sb.n_scored),
            _metric("ttft_ms", sa.ttft_ms_mean, sb.ttft_ms_mean, sa.n_scored, sb.n_scored),
            _metric("total_ms", sa.total_ms_mean, sb.total_ms_mean, sa.n_scored, sb.n_scored),
        )
        return EvaluationComparison(a_id, b_id, metrics, _warnings(a, b))

    def _get(self, evaluation_id: str) -> EvaluationRecord:
        record = self._repository.get(evaluation_id)
        if record is None:
            raise EvaluationNotFoundError("evaluation not found")
        return record
