"""Check one benchmark record against a named baseline, metric by metric.

Only records that measured the same thing are judged: model, revision, prompt identity,
generation config and prompt token count must match and both records must have completed.
Differences in machine or software are returned as warnings (comparing across a software change
is a legitimate use). Total time is left out when the outputs differ in length. The verdicts come
from ``judge_metric``; nothing is stored.
"""

import math
from dataclasses import dataclass

from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.use_cases.compare_benchmarks import comparison_warnings
from app.application.use_cases.manage_baselines import ManageBaselines
from app.domain.benchmarks.benchmark import BenchmarkRecord, same_output_length
from app.domain.benchmarks.regression import (
    CONFIDENCE,
    METHOD,
    METRICS,
    RESAMPLES,
    MetricJudgement,
    judge_metric,
)
from app.domain.exceptions import BenchmarkNotFoundError, InvalidBenchmarkConfigError


@dataclass(frozen=True)
class RegressionResult:
    baseline_name: str
    baseline_id: str
    candidate_id: str
    tolerance_percent: float
    method: str
    confidence: float
    resamples: int
    comparable: bool
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    metrics: tuple[MetricJudgement, ...]


def _reasons(base: BenchmarkRecord, cand: BenchmarkRecord) -> tuple[str, ...]:
    found: list[str] = []
    if base.status != "completed":
        found.append("baseline record is not completed")
    if cand.status != "completed":
        found.append("candidate record is not completed")
    if base.model_id != cand.model_id:
        found.append("model differs")
    if base.revision != cand.revision:
        found.append("model revision differs")
    if base.prompt_sha256 is None or cand.prompt_sha256 is None:
        found.append("prompt identity unknown")
    elif base.prompt_sha256 != cand.prompt_sha256:
        found.append("prompt differs")
    if dict(base.config) != dict(cand.config):
        found.append("generation config differs")
    if base.prompt_tokens != cand.prompt_tokens:
        found.append("prompt token counts differ")
    return tuple(found)


class CheckRegression:
    def __init__(self, benchmarks: BenchmarkRepository, baselines: ManageBaselines) -> None:
        self._benchmarks = benchmarks
        self._baselines = baselines

    def execute(
        self, baseline_name: str, candidate_id: str, tolerance_percent: float
    ) -> RegressionResult:
        if not math.isfinite(tolerance_percent) or not 0 <= tolerance_percent <= 100:
            raise InvalidBenchmarkConfigError("tolerance_percent must be between 0 and 100")
        baseline = self._baselines.get(baseline_name)
        base = self._benchmarks.get(baseline.benchmark_id)
        cand = self._benchmarks.get(candidate_id)
        if base is None or cand is None:
            raise BenchmarkNotFoundError("benchmark not found")
        reasons = _reasons(base, cand)
        metrics: tuple[MetricJudgement, ...] = ()
        # A run that stops early is not faster: no total-time verdict across output lengths.
        same_length = same_output_length(base.observations, cand.observations)
        if not reasons:
            metrics = tuple(
                judge_metric(
                    name,
                    [getattr(o, name) for o in base.observations],
                    [getattr(o, name) for o in cand.observations],
                    tolerance_percent,
                )
                for name in METRICS
                if same_length or name != "total_ms"
            )
        return RegressionResult(
            baseline_name,
            base.benchmark_id,
            cand.benchmark_id,
            tolerance_percent,
            METHOD,
            CONFIDENCE,
            RESAMPLES,
            not reasons,
            reasons,
            comparison_warnings(base, cand),
            metrics,
        )
