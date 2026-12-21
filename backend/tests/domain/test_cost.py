import math

import pytest

from app.domain.benchmarks.benchmark import BenchmarkObservation
from app.domain.benchmarks.cost import ASSUMPTIONS, estimate_cost


def obs(tps, total_ms=1000.0, index=0):
    return BenchmarkObservation(index, 5, 10.0, 5.0, tps, total_ms, (1, 2, 3, 4, 5))


def test_cost_matches_the_hand_computed_formulas():
    result = estimate_cost([obs(100.0, 2000.0), obs(100.0, 2000.0)], 3.6, "USD")
    assert result.cost_per_million_output_tokens == pytest.approx(10.0)  # 3.6/(100*3600)*1e6
    assert result.cost_per_request == pytest.approx(0.002)  # 3.6 * 2000 / 3_600_000
    assert (result.n_observations, result.hourly_price, result.currency) == (2, 3.6, "USD")
    assert result.mean_decode_tps == 100.0 and result.mean_total_ms == 2000.0


def test_null_decode_tps_is_skipped_and_none_present_gives_no_token_cost():
    mixed = estimate_cost([obs(None), obs(50.0)], 1.0, "EUR")
    assert mixed.mean_decode_tps == 50.0
    none = estimate_cost([obs(None)], 1.0, "EUR")
    assert none.cost_per_million_output_tokens is None and none.cost_per_request is not None


def test_zero_mean_throughput_gives_no_token_cost():
    assert estimate_cost([obs(0.0)], 1.0, "USD").cost_per_million_output_tokens is None


def test_no_observations_gives_nothing_but_the_inputs():
    result = estimate_cost([], 1.0, "USD")
    assert result.n_observations == 0
    assert result.cost_per_request is None and result.cost_per_million_output_tokens is None


@pytest.mark.parametrize("price", [0, -1, 1_000_001, math.nan, math.inf])
def test_a_price_outside_the_range_is_refused(price):
    with pytest.raises(ValueError):
        estimate_cost([obs(10.0)], price, "USD")


@pytest.mark.parametrize("currency", ["usd", "US", "USDX", "", "U$D", "US1"])
def test_a_currency_that_is_not_three_capitals_is_refused(currency):
    with pytest.raises(ValueError):
        estimate_cost([obs(10.0)], 1.0, currency)


def test_the_assumptions_are_fixed_and_name_the_main_exclusions():
    text = " ".join(ASSUMPTIONS).lower()
    assert len(ASSUMPTIONS) >= 5
    for word in ("idle", "batching", "model load", "storage", "network", "100%"):
        assert word in text


def test_the_assumptions_say_the_per_token_cost_covers_decode_only():
    text = " ".join(ASSUMPTIONS).lower()
    assert "decode" in text and "first token" in text
