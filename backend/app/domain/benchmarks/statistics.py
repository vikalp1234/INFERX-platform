"""Percentiles and outlier counts for benchmark samples (pure Python, no dependencies).

Method: linear interpolation between order statistics ("type 7"): for sorted values
``x[0..n-1]`` the position is ``h = (n - 1) * p``. A percentile is reported only when the
sample count reaches ``MIN_SAMPLES``; below that the value is ``None`` and never guessed.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

PERCENTILE_METHOD = "linear interpolation between order statistics (type 7)"

MIN_SAMPLES: Mapping[str, int] = MappingProxyType({"p50": 5, "p95": 20, "p99": 100})
_FRACTIONS: Mapping[str, float] = MappingProxyType({"p50": 0.5, "p95": 0.95, "p99": 0.99})
_MIN_OUTLIER_SAMPLES = 8


@dataclass(frozen=True)
class PercentileResult:
    value: float | None
    n: int
    required_n: int
    reason: Literal["insufficient_samples"] | None


def percentile(sorted_values: Sequence[float], p: float) -> float:
    """Type 7 percentile of already sorted values; ``p`` in 0..1."""
    if not sorted_values:
        raise ValueError("percentile of an empty sample")
    if not 0.0 <= p <= 1.0:
        raise ValueError("p must be between 0 and 1")
    h = (len(sorted_values) - 1) * p
    lower = math.floor(h)
    fraction = h - lower
    if fraction == 0.0:
        return float(sorted_values[lower])
    # x0*(1-f) + x1*f stays finite for extreme magnitudes where x1 - x0 would overflow.
    return (
        float(sorted_values[lower]) * (1.0 - fraction) + float(sorted_values[lower + 1]) * fraction
    )


def _present(values: Iterable[float | None]) -> list[float]:
    return sorted(float(v) for v in values if v is not None)


def percentile_results(values: Iterable[float | None]) -> dict[str, PercentileResult]:
    present = _present(values)
    n = len(present)
    results: dict[str, PercentileResult] = {}
    for key, fraction in _FRACTIONS.items():
        required = MIN_SAMPLES[key]
        if n >= required:
            results[key] = PercentileResult(percentile(present, fraction), n, required, None)
        else:
            results[key] = PercentileResult(None, n, required, "insufficient_samples")
    return results


def outlier_count(values: Iterable[float | None]) -> int | None:
    """Values outside [Q1 - 1.5 IQR, Q3 + 1.5 IQR] (type 7 quartiles); ``None`` below 8 samples.
    Outliers are counted, never removed."""
    present = _present(values)
    if len(present) < _MIN_OUTLIER_SAMPLES:
        return None
    q1, q3 = percentile(present, 0.25), percentile(present, 0.75)
    spread = 1.5 * (q3 - q1)
    low, high = q1 - spread, q3 + spread
    return sum(1 for v in present if v < low or v > high)
