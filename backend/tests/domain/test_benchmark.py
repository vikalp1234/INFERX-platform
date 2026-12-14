from datetime import UTC, datetime

import pytest

from app.domain.benchmarks.benchmark import (
    LIMITATIONS,
    BenchmarkObservation,
    BenchmarkRecord,
    summarize,
    validate_counts,
    validate_label,
)
from app.domain.exceptions import InvalidBenchmarkConfigError


def obs(i, ttft=1.0, tpot=2.0, tps=3.0, total=4.0):
    return BenchmarkObservation(i, 3, ttft, tpot, tps, total, (1, 2, 3))


def record(observations):
    return BenchmarkRecord(
        benchmark_id="b1",
        created_at=datetime(2026, 11, 29, tzinfo=UTC),
        label=None,
        status="completed",
        error_code=None,
        model_id="m",
        revision="r",
        prompt_tokens=5,
        config={"max_new_tokens": 3},
        warmup_runs=1,
        measured_runs=len(observations),
        observations=tuple(observations),
        environment={"python": "3"},
        limitations=LIMITATIONS,
    )


def test_summarize_ignores_none_and_reports_n():
    s = summarize([1.0, None, 3.0, 2.0])
    assert (s.n, s.min, s.mean, s.median, s.max) == (3, 1.0, 2.0, 2.0, 3.0)


def test_summarize_empty_is_all_none_with_n_zero():
    s = summarize([None, None])
    assert (s.n, s.min, s.mean, s.median, s.max) == (0, None, None, None, None)


def test_summarize_median_even_count():
    assert summarize([1, 2, 3, 4]).median == 2.5


@pytest.mark.parametrize("warmup,measured", [(-1, 1), (6, 1), (0, 0), (0, 201)])
def test_validate_counts_rejects_out_of_bounds(warmup, measured):
    with pytest.raises(InvalidBenchmarkConfigError):
        validate_counts(warmup, measured)


@pytest.mark.parametrize("warmup,measured", [(0, 1), (5, 20), (1, 200)])
def test_validate_counts_accepts_bounds(warmup, measured):
    validate_counts(warmup, measured)


@pytest.mark.parametrize("label", [None, "smoke-1", "a b.c_d", "A" * 64])
def test_validate_label_accepts(label):
    validate_label(label)


@pytest.mark.parametrize("label", ["", "=cmd", "-x", "A" * 65, "x\n", " lead", "+1", "@a"])
def test_validate_label_rejects(label):
    with pytest.raises(InvalidBenchmarkConfigError):
        validate_label(label)


def test_record_summaries_cover_four_metrics():
    s = record([obs(0), obs(1, ttft=3.0)]).summaries
    assert set(s) == {"ttft_ms", "tpot_ms", "decode_tps", "total_ms"}
    assert s["ttft_ms"].mean == 2.0 and s["ttft_ms"].n == 2


def test_limitations_state_no_percentiles_and_not_protocol():
    text = " ".join(LIMITATIONS).lower()
    assert "percentile" in text and "not a benchmark protocol" in text and LIMITATIONS


def test_protocol_constants():
    from app.domain.benchmarks.benchmark import (
        PROTOCOL_LIMITATIONS,
        PROTOCOL_LIMITATIONS_SAMPLING_OFF,
        PROTOCOL_VERSION,
    )

    assert PROTOCOL_VERSION == "inferx-bench-2"
    common = (
        "Benchmark protocol inferx-bench-2: see docs/benchmark-protocol.md.",
        "Percentiles are shown only when there are enough samples (p50 >= 5, p95 >= 20, "
        "p99 >= 100) and use linear interpolation (type 7).",
        "Single process, sequential runs on one machine.",
        "Timings are adapter-observed (include tokenization, exclude queue wait), not "
        "client-observed.",
        "Comparisons report means and distributions, not statistical significance.",
    )
    assert PROTOCOL_LIMITATIONS == (
        *common,
        "Process CPU and memory are sampled during the measured runs; sampling itself uses "
        "a little CPU; GPU is not captured.",
    )
    assert PROTOCOL_LIMITATIONS_SAMPLING_OFF == (
        *common,
        "Resource sampling was off for this run (INFERX_RESOURCE_SAMPLE_INTERVAL_MS=0); "
        "GPU is not captured.",
    )


def test_record_resources_default_to_none():
    from tests.contract.benchmark_repository_contract import make_benchmark

    assert make_benchmark().resources is None


def test_record_protocol_fields_default_to_legacy_none():
    r = record([obs(0)])
    assert (r.protocol_version, r.prompt_sha256, r.prompt_chars) == (None, None, None)
