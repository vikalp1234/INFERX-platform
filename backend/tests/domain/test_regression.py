import random
import time

import pytest

from app.domain.benchmarks.regression import (
    METHOD,
    METRICS,
    MIN_VALUES,
    RESAMPLES,
    judge_metric,
)


def sample(center: float, n: int = 20, spread: float = 5.0, seed: int = 1) -> list[float]:
    rng = random.Random(seed)  # noqa: S311 - test data only
    return [center + rng.uniform(-spread, spread) for _ in range(n)]


def test_constants_match_the_documented_method():
    assert METHOD == "bootstrap difference of medians, percentile interval"
    assert RESAMPLES == 2000 and MIN_VALUES == 5
    assert METRICS == {
        "ttft_ms": "lower",
        "tpot_ms": "lower",
        "total_ms": "lower",
        "decode_tps": "higher",
    }


def test_a_clearly_slower_candidate_is_a_regression_on_a_lower_is_better_metric():
    result = judge_metric("total_ms", sample(105), sample(130, seed=2), 5)
    assert result.verdict == "regression"
    assert result.n_baseline == 20 and result.n_candidate == 20
    assert result.difference > 0 and result.interval_low > 0
    assert result.direction == "lower"


def test_a_lower_candidate_is_an_improvement_on_a_lower_is_better_metric():
    assert judge_metric("ttft_ms", sample(130), sample(105, seed=2), 5).verdict == "improvement"


def test_direction_is_reversed_for_decode_tps():
    assert judge_metric("decode_tps", sample(100), sample(70, seed=2), 5).verdict == "regression"
    assert judge_metric("decode_tps", sample(70), sample(100, seed=2), 5).verdict == "improvement"


def test_the_same_distribution_has_no_detectable_change():
    result = judge_metric("total_ms", sample(100, seed=3), sample(100, seed=4), 5)
    assert result.verdict == "no_detectable_change"


def test_fewer_than_five_values_on_either_side_is_insufficient_data_with_counts():
    for baseline, candidate in ((sample(100, 4), sample(130)), (sample(100), sample(130, 4))):
        result = judge_metric("total_ms", baseline, candidate, 5)
        assert result.verdict == "insufficient_data"
        assert result.n_baseline == len(baseline) and result.n_candidate == len(candidate)
        assert result.difference is None and result.interval_low is None
    enough = judge_metric("total_ms", sample(100, 5), sample(130, 5), 5)
    assert enough.verdict != "insufficient_data"


def test_tolerance_decides_a_small_but_clear_shift():
    baseline = [100.0 + i * 0.01 for i in range(20)]
    candidate = [104.0 + i * 0.01 for i in range(20)]  # about 4% slower, interval far from 0
    assert judge_metric("total_ms", baseline, candidate, 5).verdict == "no_detectable_change"
    assert judge_metric("total_ms", baseline, candidate, 0).verdict == "regression"


def test_results_are_deterministic():
    a, b = sample(100), sample(120, seed=2)
    assert judge_metric("total_ms", a, b, 5) == judge_metric("total_ms", a, b, 5)


def test_all_equal_values_have_no_detectable_change_and_a_zero_interval():
    result = judge_metric("total_ms", [50.0] * 10, [50.0] * 10, 5)
    assert result.verdict == "no_detectable_change"
    assert (result.interval_low, result.interval_high) == (0.0, 0.0)


def test_a_baseline_median_of_zero_gives_no_percent_but_still_a_verdict():
    result = judge_metric("total_ms", [0.0] * 10, [3.0, 4.0, 5.0] * 4, 5)
    assert result.difference_percent is None
    assert result.verdict == "regression"


def test_none_values_are_skipped_and_only_present_values_are_counted():
    baseline = [None, None] + sample(100)
    candidate = sample(130, seed=2) + [None]
    result = judge_metric("total_ms", baseline, candidate, 5)
    assert result.n_baseline == 20 and result.n_candidate == 20


def test_an_unknown_metric_is_refused():
    with pytest.raises(ValueError):
        judge_metric("nope", sample(1), sample(1), 5)


def test_a_thousand_values_per_side_finish_quickly():
    a, b = sample(100, 1000), sample(101, 1000, seed=2)
    started = time.perf_counter()
    judge_metric("total_ms", a, b, 5)
    assert time.perf_counter() - started < 1.0


def test_a_big_point_difference_inside_a_wide_interval_is_not_a_regression():
    baseline = [60.0, 150.0, 90.0, 140.0, 70.0, 130.0, 100.0, 80.0]
    candidate = [70.0, 160.0, 100.0, 150.0, 80.0, 140.0, 110.0, 90.0]  # about +10% median
    result = judge_metric("total_ms", baseline, candidate, 5)
    assert result.difference_percent > 5
    assert result.interval_low < 0 < result.interval_high
    assert result.verdict == "no_detectable_change"


def test_a_big_point_improvement_inside_a_wide_interval_is_not_an_improvement():
    baseline = [70.0, 160.0, 100.0, 150.0, 80.0, 140.0, 110.0, 90.0]
    candidate = [60.0, 150.0, 90.0, 140.0, 70.0, 130.0, 100.0, 80.0]
    result = judge_metric("total_ms", baseline, candidate, 5)
    assert result.difference_percent < -5
    assert result.interval_low < 0 < result.interval_high
    assert result.verdict == "no_detectable_change"
