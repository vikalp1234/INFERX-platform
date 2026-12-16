"""Read models for observability. Counts, gauges, distributions and failure events only:
nothing here can hold prompt, dataset or generated text."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class FailureEvent:
    time: datetime
    request_id: str
    route: str  # a route template or "unmatched", never a raw path
    method: str
    status: int
    error_code: str | None
    duration_ms: float


@dataclass(frozen=True)
class Quantile:
    value: float | None  # upper bound of the histogram bucket holding the quantile
    n: int
    required_n: int
    reason: str | None  # "insufficient_samples" | "above_range" | None


@dataclass(frozen=True)
class HistogramSummary:
    count: int
    sum: float
    buckets: tuple[tuple[float, int], ...]  # (upper_bound, cumulative_count)
    p50: Quantile
    p95: Quantile
    p99: Quantile
    method: str


@dataclass(frozen=True)
class MetricSeries:
    name: str
    labels: Mapping[str, str]
    value: float


@dataclass(frozen=True)
class HistogramSeries:
    name: str
    labels: Mapping[str, str]
    summary: HistogramSummary


@dataclass(frozen=True)
class ObservabilitySummary:
    started_at: datetime
    uptime_s: float
    counters: tuple[MetricSeries, ...]
    gauges: tuple[MetricSeries, ...]
    histograms: tuple[HistogramSeries, ...]
    errors: int  # internal metrics failures; the metrics code never raises into a request


@dataclass(frozen=True)
class EventPage:
    items: tuple[FailureEvent, ...]
    dropped: int
    capacity: int
