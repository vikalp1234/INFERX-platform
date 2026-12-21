"""Regression verdict for one metric: baseline against candidate observations.

Method: the difference of medians (candidate minus baseline) with a 95% bootstrap interval:
2000 resamples of each side (with replacement), the difference of medians of each pair, the
2.5th and 97.5th percentiles (the project's type 7 percentile) of those differences. The
random generator has a fixed seed, so the same inputs always give the same answer. A verdict
needs at least ``MIN_VALUES`` present values on each side. It describes the two samples only;
it does not say why they differ.
"""

import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from app.domain.benchmarks.statistics import percentile

METHOD = "bootstrap difference of medians, percentile interval"
CONFIDENCE = 0.95
RESAMPLES = 2000
MIN_VALUES = 5
_SEED = 0

Direction = Literal["lower", "higher"]
Verdict = Literal["regression", "improvement", "no_detectable_change", "insufficient_data"]

METRICS: "MappingProxyType[str, Direction]" = MappingProxyType(
    {"ttft_ms": "lower", "tpot_ms": "lower", "total_ms": "lower", "decode_tps": "higher"}
)


@dataclass(frozen=True)
class MetricJudgement:
    metric: str
    direction: Direction
    n_baseline: int
    n_candidate: int
    median_baseline: float | None
    median_candidate: float | None
    difference: float | None
    difference_percent: float | None
    interval_low: float | None
    interval_high: float | None
    verdict: Verdict


def _present(values: Sequence[float | None]) -> list[float]:
    return [float(v) for v in values if v is not None]


def judge_metric(
    metric: str,
    baseline: Sequence[float | None],
    candidate: Sequence[float | None],
    tolerance_percent: float,
) -> MetricJudgement:
    if metric not in METRICS:
        raise ValueError("unknown metric")
    direction = METRICS[metric]
    base, cand = _present(baseline), _present(candidate)
    if len(base) < MIN_VALUES or len(cand) < MIN_VALUES:
        return MetricJudgement(
            metric, direction, len(base), len(cand), None, None, None, None, None, None,
            "insufficient_data",
        )  # fmt: skip
    median_base, median_cand = statistics.median(base), statistics.median(cand)
    difference = median_cand - median_base
    percent = None if median_base == 0 else difference / abs(median_base) * 100
    low, high = _interval(base, cand)
    sign = 1.0 if direction == "lower" else -1.0  # positive "worse" means a regression
    worse_low, worse_high = sorted((low * sign, high * sign))
    worse_percent = None if percent is None else percent * sign
    verdict: Verdict = "no_detectable_change"
    if worse_low > 0 and (worse_percent is None or worse_percent >= tolerance_percent):
        verdict = "regression"
    elif worse_high < 0 and (worse_percent is None or -worse_percent >= tolerance_percent):
        verdict = "improvement"
    return MetricJudgement(
        metric, direction, len(base), len(cand), median_base, median_cand, difference, percent,
        low, high, verdict,
    )  # fmt: skip


def _interval(base: list[float], cand: list[float]) -> tuple[float, float]:
    rng = random.Random(_SEED)  # noqa: S311 - reproducible resampling, not security
    differences = sorted(
        statistics.median(rng.choices(cand, k=len(cand)))
        - statistics.median(rng.choices(base, k=len(base)))
        for _ in range(RESAMPLES)
    )
    tail = (1 - CONFIDENCE) / 2
    return percentile(differences, tail), percentile(differences, 1 - tail)
