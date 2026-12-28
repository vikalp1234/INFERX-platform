"""Total time is not judged between records whose outputs differ in length."""

from dataclasses import replace

from app.application.use_cases.check_regression import CheckRegression
from app.application.use_cases.compare_benchmarks import comparison_warnings
from app.application.use_cases.manage_baselines import ManageBaselines
from tests.application.regression_fixtures import record
from tests.fakes.in_memory_baseline_repository import InMemoryBaselineRepository
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

WARNING = "output token counts differ; total time is not like for like"


def lengths(rec, *tokens):
    observations = tuple(
        replace(o, output_tokens=tokens[i % len(tokens)]) for i, o in enumerate(rec.observations)
    )
    return replace(rec, observations=observations)


def check(base, candidate):
    benchmarks = InMemoryBenchmarkRepository()
    benchmarks.add(base)
    benchmarks.add(candidate)
    baselines = ManageBaselines(benchmarks, InMemoryBaselineRepository())
    baselines.put("main", base.benchmark_id)
    return CheckRegression(benchmarks, baselines).execute("main", candidate.benchmark_id, 5.0)


def test_a_shorter_output_does_not_read_as_a_faster_total():
    result = check(record("base", 200.0), lengths(record("short", 50.0, seed=2), 1))
    assert result.comparable is True
    assert {m.metric for m in result.metrics} == {"ttft_ms", "tpot_ms", "decode_tps"}
    assert WARNING in result.warnings


def test_lengths_that_vary_between_runs_are_not_judged_on_total_time():
    result = check(lengths(record("base"), 5, 9), lengths(record("cand", seed=2), 5, 9))
    assert "total_ms" not in {m.metric for m in result.metrics}
    assert WARNING in result.warnings


def test_equal_lengths_still_judge_total_time_even_with_different_run_counts():
    result = check(record("base", n=10), record("cand", n=20, seed=2))
    assert "total_ms" in {m.metric for m in result.metrics}
    assert WARNING not in result.warnings


def test_the_compare_route_carries_the_same_warning():
    a = record("a")
    assert WARNING in comparison_warnings(a, lengths(record("b"), 1))
    assert WARNING not in comparison_warnings(a, record("b", seed=2))


def test_a_record_with_no_runs_gets_no_length_warning():
    empty = replace(record("b"), observations=())
    assert WARNING not in comparison_warnings(record("a"), empty)
