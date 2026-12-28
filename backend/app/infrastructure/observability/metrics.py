"""In-process metrics: a fixed catalogue, fixed-bucket histograms and a bounded event ring.

Nothing here is persisted; it resets with the process. Label values outside a closed set, and
open values beyond their cap, are stored as ``other`` so memory cannot grow with traffic. The
public methods never raise: a failure is counted in ``errors`` and logged once per exception
type, with the type name only.
"""

import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal

from app.application.dto.observability import (
    EventPage,
    FailureEvent,
    HistogramSeries,
    HistogramSummary,
    MetricSeries,
    ObservabilitySummary,
    Quantile,
)

logger = logging.getLogger(__name__)

MS_BUCKETS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000)
MS_BUCKETS = (*MS_BUCKETS, 10000, 30000, 60000, 120000, 300000, 600000)
TOKEN_BUCKETS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512)
QUANTILES = (("p50", 0.5, 5), ("p95", 0.95, 20), ("p99", 0.99, 100))
METHOD = "histogram_bucket_upper_bound"
OTHER = "other"

_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_STATUS_CLASSES = frozenset({"2xx", "3xx", "4xx", "5xx", "aborted"})
_KINDS = frozenset({"generate", "stream", "benchmark_run", "evaluation_item"})
_OUTCOMES = frozenset({"completed", "failed", "cancelled"})
_WORKER_OUTCOMES = frozenset({"completed", "failed", "cancelled", "crashed", "timeout"})
_JOB_KINDS = frozenset({"benchmark", "experiment", "evaluation", "matrix"})
_MAX_OPEN_VALUES = 64


@dataclass(frozen=True)
class MetricSpec:
    kind: Literal["counter", "gauge", "histogram"]
    labels: tuple[str, ...] = ()
    allowed: Mapping[str, frozenset[str]] = field(default_factory=dict)  # closed label sets
    buckets: tuple[float, ...] | None = None
    max_values: int = _MAX_OPEN_VALUES  # cap for labels without an ``allowed`` set


def _counter(labels: tuple[str, ...] = (), **allowed: frozenset[str]) -> MetricSpec:
    return MetricSpec("counter", labels, allowed)


def _histogram(labels: tuple[str, ...] = (), buckets=MS_BUCKETS, **allowed) -> MetricSpec:
    return MetricSpec("histogram", labels, allowed, buckets)


_BY_KIND = {"kind": _KINDS}
CATALOGUE: Mapping[str, MetricSpec] = {
    "http_requests_total": _counter(
        ("route", "method", "status_class"), method=_HTTP_METHODS, status_class=_STATUS_CLASSES
    ),
    "http_request_duration_ms": _histogram(("route",)),
    "queue_waiting": MetricSpec("gauge"),
    "queue_running": MetricSpec("gauge"),
    "queue_wait_ms": _histogram(),
    "requests_rejected_total": _counter(
        ("reason",), reason=frozenset({"full", "wait_timeout", "cancelled_while_queued"})
    ),
    "model_load_ms": _histogram(),
    "model_unload_ms": _histogram(),
    "model_op_failures_total": _counter(
        ("op", "outcome"),
        op=frozenset({"load", "unload"}),
        outcome=frozenset({"failed", "timeout"}),
    ),
    "inference_total": _counter(("kind", "outcome", "error_code"), kind=_KINDS, outcome=_OUTCOMES),
    "ttft_ms": _histogram(("kind",), **_BY_KIND),
    "total_ms": _histogram(("kind",), **_BY_KIND),
    "output_tokens": _histogram(("kind",), buckets=TOKEN_BUCKETS, **_BY_KIND),
    "jobs_total": _counter(("kind", "status"), kind=_JOB_KINDS, status=_OUTCOMES),
    "worker_attempts_total": _counter(("outcome",), outcome=_WORKER_OUTCOMES),
    "worker_auth_failures_total": _counter(),
    "api_key_auth_failures_total": _counter(),
}


class _Hist:
    def __init__(self, buckets: tuple[float, ...]) -> None:
        self.bounds = buckets
        self.counts = [0] * len(buckets)
        self.count = 0
        self.sum = 0.0

    def add(self, value: float) -> None:
        self.count += 1
        self.sum += value
        for i, bound in enumerate(self.bounds):
            if value <= bound:
                self.counts[i] += 1
                return

    def summary(self) -> HistogramSummary:
        cumulative: list[tuple[float, int]] = []
        running = 0
        for bound, c in zip(self.bounds, self.counts, strict=True):
            running += c
            cumulative.append((bound, running))
        quantiles = []
        for _name, q, required in QUANTILES:
            quantiles.append(self._quantile(q, required, cumulative))
        return HistogramSummary(self.count, self.sum, tuple(cumulative), *quantiles, METHOD)

    def _quantile(self, q: float, required: int, cumulative: list[tuple[float, int]]) -> Quantile:
        n = self.count
        if n < required:
            return Quantile(None, n, required, "insufficient_samples")
        target = math.ceil(q * n)
        for bound, running in cumulative:
            if running >= target:
                return Quantile(float(bound), n, required, None)
        return Quantile(None, n, required, "above_range")


def _truncate(value: str, limit: int) -> str:
    return value[:limit]


class InMemoryMetrics:
    """Implements both ``MetricsPort`` and ``MetricsReaderPort``."""

    def __init__(
        self,
        event_buffer_size: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._hists: dict[tuple[str, tuple[tuple[str, str], ...]], _Hist] = {}
        self._open_values: dict[tuple[str, str], set[str]] = {}
        self._events: deque[FailureEvent] = deque(maxlen=event_buffer_size)
        self._capacity = event_buffer_size
        self._seen = 0
        self._errors = 0
        self._logged: set[str] = set()
        self._clock = clock
        self._monotonic = monotonic
        self._started_at = clock()
        self._started = monotonic()

    # -- recording -----------------------------------------------------------------------

    def increment(self, name: str, labels: Mapping[str, str] | None = None, value: int = 1) -> None:
        self._guard(lambda: self._update("counter", name, labels, float(value)))

    def set_gauge(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        self._guard(lambda: self._update("gauge", name, labels, float(value)))

    def observe(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        self._guard(lambda: self._update("histogram", name, labels, float(value)))

    def record_event(self, event: FailureEvent) -> None:
        def run() -> None:
            clean = replace(
                event,
                request_id=_truncate(event.request_id, 64),
                route=_truncate(event.route, 200),
                method=_truncate(event.method, 16),
                error_code=None if event.error_code is None else _truncate(event.error_code, 64),
            )
            with self._lock:
                self._events.append(clean)
                self._seen += 1

        self._guard(run)

    def _guard(self, action: Callable[[], None]) -> None:
        try:
            action()
        except Exception as exc:
            kind = type(exc).__name__
            with self._lock:
                self._errors += 1
                first = kind not in self._logged
                self._logged.add(kind)
            if first:
                logger.error("metrics_error", extra={"error_type": kind})

    def _validate(
        self, kind: str, name: str, labels: Mapping[str, str] | None
    ) -> tuple[MetricSpec, dict[str, str]]:
        spec = CATALOGUE.get(name)
        if spec is None or spec.kind != kind:
            raise ValueError("unknown metric")
        given = dict(labels or {})
        if set(given) != set(spec.labels):
            raise ValueError("wrong labels")
        return spec, {k: str(v) for k, v in given.items()}

    def _update(self, kind: str, name: str, labels: Mapping[str, str] | None, value: float) -> None:
        spec, given = self._validate(kind, name, labels)
        if kind != "counter" and (not math.isfinite(value) or (kind == "histogram" and value < 0)):
            raise ValueError("invalid value")
        with self._lock:
            clean = {k: self._normalise(spec, name, k, v) for k, v in given.items()}
            key = (name, tuple(sorted(clean.items())))
            if kind == "counter":
                self._counters[key] = self._counters.get(key, 0.0) + value
            elif kind == "gauge":
                self._gauges[key] = value
            else:
                hist = self._hists.get(key)
                if hist is None:
                    hist = self._hists[key] = _Hist(spec.buckets or MS_BUCKETS)
                hist.add(value)

    def _normalise(self, spec: MetricSpec, name: str, label: str, value: str) -> str:
        allowed = spec.allowed.get(label)
        if allowed is not None:
            return value if value in allowed else OTHER
        value = _truncate(value, 200)
        seen = self._open_values.setdefault((name, label), set())
        if value in seen:
            return value
        if len(seen) >= spec.max_values:
            return OTHER
        seen.add(value)
        return value

    # -- reading -------------------------------------------------------------------------

    def summary(self) -> ObservabilitySummary:
        with self._lock:
            counters = tuple(MetricSeries(n, dict(lb), v) for (n, lb), v in self._counters.items())
            gauges = tuple(MetricSeries(n, dict(lb), v) for (n, lb), v in self._gauges.items())
            hists = tuple(
                HistogramSeries(n, dict(lb), h.summary()) for (n, lb), h in self._hists.items()
            )
            errors = self._errors
        return ObservabilitySummary(
            started_at=self._started_at,
            uptime_s=self._monotonic() - self._started,
            counters=counters,
            gauges=gauges,
            histograms=hists,
            errors=errors,
        )

    def events(self, limit: int) -> EventPage:
        with self._lock:
            newest_first = tuple(reversed(self._events))[: max(0, limit)]
            dropped = self._seen - len(self._events)
        return EventPage(newest_first, dropped, self._capacity)
