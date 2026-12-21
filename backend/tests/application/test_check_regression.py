from dataclasses import replace

import pytest

from app.application.use_cases.check_regression import CheckRegression
from app.application.use_cases.manage_baselines import ManageBaselines
from app.domain.benchmarks.regression import METHOD
from app.domain.exceptions import (
    BaselineNotFoundError,
    BenchmarkNotFoundError,
    InvalidBenchmarkConfigError,
)
from tests.application.regression_fixtures import MARKER, observation, record
from tests.fakes.in_memory_baseline_repository import InMemoryBaselineRepository
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


def make(base, *others):
    benchmarks = InMemoryBenchmarkRepository()
    for r in (base, *others):
        benchmarks.add(r)
    manage = ManageBaselines(benchmarks, InMemoryBaselineRepository())
    manage.put("main", base.benchmark_id)
    return CheckRegression(benchmarks, manage), benchmarks


def test_a_comparable_pair_gets_a_verdict_for_each_of_the_four_metrics():
    check, _ = make(record("base", 100.0), record("slow", 130.0, seed=2))
    result = check.execute("main", "slow", 5.0)
    assert result.comparable and result.reasons == ()
    assert (result.baseline_name, result.baseline_id, result.candidate_id) == (
        "main",
        "base",
        "slow",
    )
    assert result.method == METHOD and result.confidence == 0.95 and result.resamples == 2000
    by_metric = {m.metric: m for m in result.metrics}
    assert set(by_metric) == {"ttft_ms", "tpot_ms", "total_ms", "decode_tps"}
    assert by_metric["total_ms"].verdict == "regression"
    assert by_metric["ttft_ms"].verdict == "regression"  # ttft is a share of total in the fixture


def test_the_same_record_against_itself_has_no_detectable_change():
    check, _ = make(record("base", 100.0))
    metrics = check.execute("main", "base", 5.0).metrics
    assert {m.verdict for m in metrics if m.metric == "total_ms"} == {"no_detectable_change"}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"model_id": "other/model"}, "model differs"),
        ({"revision": "b" * 40}, "model revision differs"),
        ({"prompt_sha256": "c" * 64}, "prompt differs"),
        ({"prompt_sha256": None}, "prompt identity unknown"),
        ({"config": {"max_new_tokens": 9, "temperature": 0.0}}, "generation config differs"),
        ({"prompt_tokens": 8}, "prompt token counts differ"),
        ({"status": "failed"}, "candidate record is not completed"),
        ({"status": "cancelled"}, "candidate record is not completed"),
    ],
)
def test_each_difference_that_matters_makes_the_pair_not_comparable(change, reason):
    check, _ = make(record("base"), record("cand", seed=2, **change))
    result = check.execute("main", "cand", 5.0)
    assert not result.comparable and reason in result.reasons and result.metrics == ()


def test_a_baseline_that_is_not_completed_is_not_comparable_either():
    base = record("base")
    check, benchmarks = make(base, record("cand", seed=2))
    benchmarks.delete("base")
    benchmarks.add(replace(base, status="failed"))
    result = check.execute("main", "cand", 5.0)
    assert not result.comparable and "baseline record is not completed" in result.reasons


def test_a_missing_prompt_hash_on_both_sides_is_unknown_not_equal():
    check, _ = make(record("base", prompt_sha256=None), record("cand", prompt_sha256=None))
    assert "prompt identity unknown" in check.execute("main", "cand", 5.0).reasons


def test_an_environment_difference_stays_comparable_with_a_warning():
    check, _ = make(record("base"), record("cand", seed=2, environment={"engine": "fake"}))
    result = check.execute("main", "cand", 5.0)
    assert result.comparable and "environment differs" in result.warnings


def test_few_observations_give_insufficient_data_and_still_comparable():
    check, _ = make(record("base"), record("cand", n=3, seed=2))
    result = check.execute("main", "cand", 5.0)
    assert result.comparable
    assert {m.verdict for m in result.metrics} == {"insufficient_data"}
    assert {m.n_candidate for m in result.metrics} == {3}


def test_null_throughput_values_are_counted_only_when_present():
    obs = tuple(observation(i, 100.0 + i, None if i < 10 else 100.0) for i in range(20))
    check, _ = make(record("base"), record("cand", seed=2, observations=obs))
    by_metric = {m.metric: m for m in check.execute("main", "cand", 5.0).metrics}
    assert by_metric["decode_tps"].n_candidate == 10 and by_metric["decode_tps"].n_baseline == 20


def test_unknown_baseline_candidate_and_a_deleted_baseline_record():
    check, benchmarks = make(record("base"), record("cand", seed=2))
    with pytest.raises(BaselineNotFoundError):
        check.execute("nope", "cand", 5.0)
    with pytest.raises(BenchmarkNotFoundError):
        check.execute("main", "nope", 5.0)
    benchmarks.delete("base")
    with pytest.raises(BaselineNotFoundError):
        check.execute("main", "cand", 5.0)


@pytest.mark.parametrize("tolerance", [-0.1, 100.1, float("nan"), float("inf")])
def test_a_tolerance_outside_zero_to_one_hundred_is_refused(tolerance):
    check, _ = make(record("base"), record("cand", seed=2))
    with pytest.raises(InvalidBenchmarkConfigError):
        check.execute("main", "cand", tolerance)


def test_no_prompt_text_can_appear_in_a_result():
    check, _ = make(record("base"), record("cand", seed=2))
    assert MARKER not in repr(check.execute("main", "cand", 5.0))
