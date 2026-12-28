"""Benchmark value objects. Legacy records (v1.x) are "basic benchmarks"; new records follow
the protocol in docs/benchmark-protocol.md.

A benchmark is a warm-up plus N measured generations of one prompt and configuration.
Raw observations are preserved. Summaries are n/min/mean/median/max plus percentiles that are
reported only with enough samples (see ``statistics``).
No prompt text, generated text or token ids are ever held here.
"""

import re
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from app.domain.benchmarks.resources import ResourceSummary
from app.domain.benchmarks.statistics import PercentileResult, outlier_count, percentile_results
from app.domain.exceptions import InvalidBenchmarkConfigError

MAX_WARMUP_RUNS = 5
MAX_MEASURED_RUNS = 200
PROTOCOL_VERSION = "inferx-bench-2"

LIMITATIONS: tuple[str, ...] = (
    "Basic benchmark: not a benchmark protocol.",
    "No percentiles are reported; summaries are n, min, mean, median and max only.",
    "Single process, sequential runs on one machine.",
    "Timings are adapter-observed (include tokenization, exclude queue wait), not client-observed.",
)

# Limitations of records that follow the protocol (legacy v1.x records keep LIMITATIONS).
_PROTOCOL_LIMITATIONS_COMMON: tuple[str, ...] = (
    "Benchmark protocol inferx-bench-2: see docs/benchmark-protocol.md.",
    "Percentiles are shown only when there are enough samples (p50 >= 5, p95 >= 20, "
    "p99 >= 100) and use linear interpolation (type 7).",
    "Single process, sequential runs on one machine.",
    "Timings are adapter-observed (include tokenization, exclude queue wait), not client-observed.",
    "Comparisons report means and distributions, not statistical significance.",
)

PROTOCOL_LIMITATIONS: tuple[str, ...] = (
    *_PROTOCOL_LIMITATIONS_COMMON,
    "Process CPU and memory are sampled during the measured runs; sampling itself uses "
    "a little CPU; GPU is not captured.",
)

PROTOCOL_LIMITATIONS_SAMPLING_OFF: tuple[str, ...] = (
    *_PROTOCOL_LIMITATIONS_COMMON,
    "Resource sampling was off for this run (INFERX_RESOURCE_SAMPLE_INTERVAL_MS=0); "
    "GPU is not captured.",
)

_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
_METRICS = ("ttft_ms", "tpot_ms", "decode_tps", "total_ms")


@dataclass(frozen=True)
class BenchmarkObservation:
    index: int
    output_tokens: int
    ttft_ms: float | None
    tpot_ms: float | None
    decode_tps: float | None
    total_ms: float
    token_offsets_ns: tuple[int, ...]


def same_output_length(
    a: Sequence[BenchmarkObservation], b: Sequence[BenchmarkObservation]
) -> bool:
    """Did every run on both sides produce the same number of tokens?

    Only then is total time like for like: a run that stops early is not a faster one.
    """
    lengths = {o.output_tokens for o in a}
    return len(lengths) == 1 and lengths == {o.output_tokens for o in b}


@dataclass(frozen=True)
class MetricSummary:
    n: int
    min: float | None
    mean: float | None
    median: float | None
    max: float | None
    percentiles: Mapping[str, PercentileResult] = field(
        default_factory=lambda: percentile_results([])
    )
    outliers: int | None = None


def summarize(values: Iterable[float | None]) -> MetricSummary:
    present = [float(v) for v in values if v is not None]
    if not present:
        return MetricSummary(0, None, None, None, None)
    return MetricSummary(
        len(present),
        min(present),
        statistics.fmean(present),
        float(statistics.median(present)),
        max(present),
        percentile_results(present),
        outlier_count(present),
    )


@dataclass(frozen=True)
class BenchmarkRecord:
    benchmark_id: str
    created_at: datetime  # timezone-aware UTC
    label: str | None
    status: Literal["completed", "failed", "cancelled"]
    error_code: str | None
    model_id: str
    revision: str
    prompt_tokens: int
    config: Mapping[str, object]
    warmup_runs: int
    measured_runs: int  # requested count; len(observations) may be lower when failed
    observations: tuple[BenchmarkObservation, ...]
    environment: Mapping[str, str]
    limitations: tuple[str, ...]
    source: Literal["live"] = "live"
    protocol_version: str | None = None  # None = legacy v1.x basic benchmark
    prompt_sha256: str | None = None  # SHA-256 (hex) of the prompt; the text is never stored
    prompt_chars: int | None = None
    resources: ResourceSummary | None = None  # None = not captured (older protocol or sampling off)
    # Experiment point tags (None for ordinary benchmarks)
    experiment_id: str | None = None
    experiment_run_id: str | None = None
    point_index: int | None = None
    point_label: str | None = None
    kv_cache_estimate_bytes: int | None = None  # derived from model config, never measured

    @property
    def summaries(self) -> dict[str, MetricSummary]:
        return {m: summarize(getattr(o, m) for o in self.observations) for m in _METRICS}


def validate_counts(warmup_runs: int, measured_runs: int) -> None:
    if not 0 <= warmup_runs <= MAX_WARMUP_RUNS:
        raise InvalidBenchmarkConfigError(f"warmup_runs must be 0..{MAX_WARMUP_RUNS}")
    if not 1 <= measured_runs <= MAX_MEASURED_RUNS:
        raise InvalidBenchmarkConfigError(f"measured_runs must be 1..{MAX_MEASURED_RUNS}")


def validate_label(label: str | None) -> None:
    if label is not None and _LABEL.fullmatch(label) is None:
        raise InvalidBenchmarkConfigError("label must match [A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
