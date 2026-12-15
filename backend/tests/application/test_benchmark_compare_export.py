import dataclasses
from datetime import UTC, datetime

import pytest

from app.application.use_cases.benchmark_history import BenchmarkHistory
from app.application.use_cases.compare_benchmarks import CompareBenchmarks
from app.application.use_cases.export_benchmark import ExportBenchmark
from app.domain.benchmarks.benchmark import LIMITATIONS, BenchmarkObservation, BenchmarkRecord
from app.domain.exceptions import BenchmarkNotFoundError
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


def obs(i, ttft=10.0, tpot=2.0, tps=500.0, total=40.0, tokens=3):
    return BenchmarkObservation(i, tokens, ttft, tpot, tps, total, (1, 2, 3))


def rec(bid="a", n=3, **overrides):
    fields = {
        "benchmark_id": bid,
        "created_at": datetime(2026, 11, 29, tzinfo=UTC),
        "label": "smoke",
        "status": "completed",
        "error_code": None,
        "model_id": "m",
        "revision": "r",
        "prompt_tokens": 5,
        "config": {"max_new_tokens": 3, "temperature": 0.0},
        "warmup_runs": 1,
        "measured_runs": n,
        "observations": tuple(obs(i) for i in range(n)),
        "environment": {"python": "3.12", "device": "cpu"},
        "limitations": LIMITATIONS,
    }
    fields.update(overrides)
    return BenchmarkRecord(**fields)


def repo_with(*records):
    repo = InMemoryBenchmarkRepository()
    for r in records:
        repo.add(r)
    return repo


def metric(cmp, name):
    return next(m for m in cmp.metrics if m.metric == name)


def test_compare_means_delta_and_percent():
    b = rec("b", observations=tuple(obs(i, ttft=15.0) for i in range(3)))
    cmp = CompareBenchmarks(repo_with(rec("a"), b)).execute("a", "b")
    m = metric(cmp, "ttft_ms")
    assert (m.mean_a, m.mean_b, m.delta, m.delta_percent) == (10.0, 15.0, 5.0, 50.0)
    assert (m.n_a, m.n_b) == (3, 3) and {x.metric for x in cmp.metrics} == {
        "ttft_ms",
        "tpot_ms",
        "decode_tps",
        "total_ms",
    }


def test_percent_is_none_when_baseline_mean_zero_or_missing():
    zero = rec("a", observations=tuple(obs(i, ttft=0.0, tpot=None) for i in range(3)))
    cmp = CompareBenchmarks(repo_with(zero, rec("b"))).execute("a", "b")
    assert metric(cmp, "ttft_ms").delta_percent is None and metric(cmp, "ttft_ms").delta == 10.0
    t = metric(cmp, "tpot_ms")
    assert t.mean_a is None and t.delta is None and t.delta_percent is None


def test_identical_records_have_no_comparability_warnings():
    cmp = CompareBenchmarks(repo_with(rec("a"), rec("b"))).execute("a", "b")
    assert cmp.warnings == ()
    assert CompareBenchmarks(repo_with(rec("a"))).execute("a", "a").warnings == ()


@pytest.mark.parametrize(
    "field,value",
    [
        ("model_id", "other"),
        ("revision", "other"),
        ("prompt_tokens", 6),
        ("config", {"max_new_tokens": 9}),
        ("environment", {"python": "3.13"}),
        ("measured_runs", 5),
    ],
)
def test_warning_for_each_difference(field, value):
    cmp = CompareBenchmarks(repo_with(rec("a"), rec("b", **{field: value}))).execute("a", "b")
    assert len(cmp.warnings) == 1 and field.split("_")[0] in cmp.warnings[0].lower()


def test_warning_for_failed_or_tiny_sample():
    failed = rec("b", status="failed", error_code="inference_failed")
    assert any(
        "failed" in w
        for w in CompareBenchmarks(repo_with(rec("a"), failed)).execute("a", "b").warnings
    )
    tiny = rec("b", n=2)
    warnings = CompareBenchmarks(repo_with(rec("a"), tiny)).execute("a", "b").warnings
    assert any("fewer than 3" in w for w in warnings)


def test_compare_missing_id_raises_not_found():
    with pytest.raises(BenchmarkNotFoundError):
        CompareBenchmarks(repo_with(rec("a"))).execute("a", "zzz")


def test_history_list_get_delete():
    h = BenchmarkHistory(repo_with(rec("a"), rec("b")))
    page = h.list(1, 0)
    assert page.total == 2 and len(page.items) == 1
    assert h.get("a").benchmark_id == "a"
    h.delete("a")
    for call in (lambda: h.get("a"), lambda: h.delete("a")):
        with pytest.raises(BenchmarkNotFoundError):
            call()


def test_csv_header_rows_and_null_cells():
    r = rec("a", observations=(obs(0), dataclasses.replace(obs(1), tpot_ms=None, decode_tps=None)))
    lines = ExportBenchmark(repo_with(r)).csv("a").splitlines()
    assert lines[0] == "benchmark_id,index,output_tokens,ttft_ms,tpot_ms,decode_tps,total_ms"
    assert lines[1] == "a,0,3,10.0,2.0,500.0,40.0"
    assert lines[2] == "a,1,3,10.0,,,40.0"


def test_csv_contains_no_label_or_model_text():
    text = ExportBenchmark(repo_with(rec("a"))).csv("a")
    assert "smoke" not in text and "m," not in text.splitlines()[1]


def test_json_document_has_limitations_summaries_and_offsets():
    doc = ExportBenchmark(repo_with(rec("a"))).json_document("a")
    assert doc["label"] == "smoke" and doc["limitations"] == list(LIMITATIONS)
    assert doc["observations"][0]["token_offsets_ns"] == [1, 2, 3]
    assert doc["summaries"]["ttft_ms"]["n"] == 3 and doc["created_at"].endswith("Z")
    import json

    json.dumps(doc)
    with pytest.raises(BenchmarkNotFoundError):
        ExportBenchmark(repo_with()).csv("a")


def test_compare_warns_about_a_cancelled_record():
    from dataclasses import replace

    repo = InMemoryBenchmarkRepository()
    a = rec("a")
    b = replace(rec("b"), status="cancelled")
    repo.add(a)
    repo.add(b)
    warnings = CompareBenchmarks(repo).execute("a", "b").warnings
    assert "benchmark B was cancelled; its observations are incomplete" in warnings


def test_compare_warns_when_protocol_versions_differ_including_legacy_vs_new():
    from dataclasses import replace

    repo = InMemoryBenchmarkRepository()
    repo.add(rec("legacy"))
    repo.add(replace(rec("new"), protocol_version="inferx-bench-1"))
    repo.add(replace(rec("new2"), protocol_version="inferx-bench-1"))
    repo.add(replace(rec("future"), protocol_version="inferx-bench-2"))
    text = "protocol version differs between the two benchmarks"
    assert text in CompareBenchmarks(repo).execute("legacy", "new").warnings
    assert text in CompareBenchmarks(repo).execute("new", "future").warnings
    assert text not in CompareBenchmarks(repo).execute("new", "new2").warnings


def test_compare_warns_about_different_prompts_only_when_both_hashes_exist():
    from dataclasses import replace

    repo = InMemoryBenchmarkRepository()
    repo.add(replace(rec("a"), prompt_sha256="a" * 64))
    repo.add(replace(rec("b"), prompt_sha256="b" * 64))
    repo.add(rec("legacy"))
    text = "prompt differs between the two benchmarks (hash)"
    assert text in CompareBenchmarks(repo).execute("a", "b").warnings
    assert text not in CompareBenchmarks(repo).execute("a", "legacy").warnings
    assert text not in CompareBenchmarks(repo).execute("a", "a").warnings


def test_compare_warns_when_engines_differ_and_stays_silent_when_one_lacks_the_key():
    from dataclasses import replace

    text = "engine differs between the two benchmarks"
    base = {"python": "3.12", "device": "cpu"}
    repo = InMemoryBenchmarkRepository()
    repo.add(replace(rec("a"), environment={**base, "engine": "transformers"}))
    repo.add(replace(rec("b"), environment={**base, "engine": "other"}))
    repo.add(replace(rec("old"), environment=base))
    repo.add(replace(rec("same"), environment={**base, "engine": "transformers"}))
    assert text in CompareBenchmarks(repo).execute("a", "b").warnings
    assert text not in CompareBenchmarks(repo).execute("a", "old").warnings
    assert text not in CompareBenchmarks(repo).execute("a", "same").warnings
