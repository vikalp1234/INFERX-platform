from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.application.use_cases.manage_baselines import MAX_BASELINES, ManageBaselines
from app.domain.exceptions import (
    BaselineNotFoundError,
    BenchmarkNotCompletedError,
    BenchmarkNotFoundError,
    InvalidBenchmarkConfigError,
    OverloadedError,
)
from tests.application.regression_fixtures import record
from tests.fakes.in_memory_baseline_repository import InMemoryBaselineRepository
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def make(*records):
    benchmarks = InMemoryBenchmarkRepository()
    for r in records:
        benchmarks.add(r)
    baselines = InMemoryBaselineRepository()
    return ManageBaselines(benchmarks, baselines, lambda: NOW), benchmarks, baselines


def test_put_get_list_replace_and_delete():
    manage, _, _ = make(record("b1"), record("b2"))
    saved = manage.put("main", "b1")
    assert (saved.name, saved.benchmark_id, saved.created_at) == ("main", "b1", NOW)
    assert manage.get("main") == saved
    manage.put("main", "b2")
    assert [b.benchmark_id for b in manage.list()] == ["b2"]
    manage.delete("main")
    with pytest.raises(BaselineNotFoundError):
        manage.get("main")
    with pytest.raises(BaselineNotFoundError):
        manage.delete("main")


@pytest.mark.parametrize("name", ["", "-x", "a b", "../x", "x" * 65, ".hidden", "a/b"])
def test_a_bad_name_is_refused(name):
    manage, _, _ = make(record("b1"))
    with pytest.raises(InvalidBenchmarkConfigError):
        manage.put(name, "b1")


def test_a_name_of_64_characters_is_accepted():
    manage, _, _ = make(record("b1"))
    assert manage.put("x" * 64, "b1").name == "x" * 64


def test_a_missing_record_is_not_found_and_a_record_that_did_not_complete_is_refused():
    manage, _, _ = make(record("failed", status="failed"), record("cancelled", status="cancelled"))
    with pytest.raises(BenchmarkNotFoundError):
        manage.put("main", "nope")
    for target in ("failed", "cancelled"):
        with pytest.raises(BenchmarkNotCompletedError):
            manage.put("main", target)


def test_the_cap_refuses_a_new_name_but_allows_replacing_one():
    manage, _, baselines = make(record("b1"))
    for i in range(MAX_BASELINES):
        manage.put(f"n{i}", "b1")
    with pytest.raises(OverloadedError):
        manage.put("one-more", "b1")
    manage.put("n0", "b1")  # replacing is fine
    assert baselines.count() == MAX_BASELINES


def test_the_cap_ignores_baselines_whose_record_is_gone():
    manage, benchmarks, _ = make(record("gone"), record("keep"))
    for i in range(MAX_BASELINES):
        manage.put(f"n{i}", "gone")
    benchmarks.delete("gone")
    assert manage.put("fresh", "keep").name == "fresh"


def test_a_baseline_whose_record_was_deleted_vanishes_and_is_removed():
    manage, benchmarks, baselines = make(record("b1"), record("b2"))
    manage.put("gone", "b1")
    manage.put("kept", "b2")
    benchmarks.delete("b1")
    assert [b.name for b in manage.list()] == ["kept"]
    assert baselines.get("gone") is None
    manage.put("again", "b2")
    benchmarks.delete("b2")
    with pytest.raises(BaselineNotFoundError):
        manage.get("again")
    assert baselines.get("again") is None  # removed when read


def test_replace_keeps_nothing_of_the_old_record():
    manage, _, baselines = make(record("b1"), replace(record("b2"), label="x"))
    manage.put("main", "b1")
    manage.put("main", "b2")
    assert baselines.get("main").benchmark_id == "b2"
