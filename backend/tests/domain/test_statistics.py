import math

import pytest

from app.domain.benchmarks.benchmark import summarize
from app.domain.benchmarks.statistics import (
    MIN_SAMPLES,
    PERCENTILE_METHOD,
    outlier_count,
    percentile,
    percentile_results,
)


def seq(n):
    return [float(i) for i in range(1, n + 1)]


def test_method_string_and_minimums_are_exact():
    assert PERCENTILE_METHOD == "linear interpolation between order statistics (type 7)"
    assert dict(MIN_SAMPLES) == {"p50": 5, "p95": 20, "p99": 100}


@pytest.mark.parametrize(
    "p,expected", [(0.0, 1.0), (0.5, 5.5), (0.95, 9.55), (0.99, 9.91), (1.0, 10.0)]
)
def test_type7_golden_vectors(p, expected):
    assert percentile(seq(10), p) == pytest.approx(expected)


def test_single_value_and_odd_median():
    assert percentile([7.0], 0.5) == 7.0
    assert percentile(seq(5), 0.5) == 3.0


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        percentile([], 0.5)
    with pytest.raises(ValueError):
        percentile(seq(3), 1.1)
    with pytest.raises(ValueError):
        percentile(seq(3), -0.1)


@pytest.mark.parametrize("key,minimum", [("p50", 5), ("p95", 20), ("p99", 100)])
def test_never_a_value_below_the_minimum_always_one_at_or_above(key, minimum):
    below = percentile_results(seq(minimum - 1))[key]
    at = percentile_results(seq(minimum))[key]
    above = percentile_results(seq(minimum + 50))[key]
    assert below.value is None and below.reason == "insufficient_samples"
    assert below.n == minimum - 1 and below.required_n == minimum
    assert at.value is not None and at.reason is None and at.n == minimum
    assert above.value is not None


def test_none_values_are_ignored_and_not_counted():
    values = [None] * 10 + seq(15)
    r = percentile_results(values)
    assert r["p50"].n == 15 and r["p50"].value is not None
    assert r["p95"].value is None and r["p95"].n == 15 and r["p95"].required_n == 20


def test_unsorted_input_equals_sorted_input():
    values = seq(30)
    assert percentile_results(list(reversed(values))) == percentile_results(values)


def test_all_equal_and_empty():
    r = percentile_results([4.2] * 120)
    assert all(r[k].value == 4.2 for k in ("p50", "p95", "p99"))
    empty = percentile_results([])
    assert all(v.value is None and v.n == 0 for v in empty.values())


def test_extreme_magnitudes_do_not_produce_nan_or_inf():
    for scale in (1e308, 1e-308):
        r = percentile_results([scale * i for i in (1, 1, 1, 1, 1)])
        assert math.isfinite(r["p50"].value)
    assert percentile([-1e308, 1e308], 0.5) == 0.0


def test_outlier_count_rules():
    assert outlier_count(seq(7)) is None
    assert outlier_count([10.0] * 9 + [1000.0]) == 1
    assert outlier_count(seq(20)) == 0
    assert outlier_count([None] * 5 + seq(8)) == 0


def test_summarize_adds_percentiles_without_changing_the_basics():
    s = summarize(seq(25))
    assert (s.n, s.min, s.max, s.median) == (25, 1.0, 25.0, 13.0)
    assert s.percentiles["p95"].value == pytest.approx(23.8)
    assert s.percentiles["p99"].value is None
    assert s.outliers == 0
