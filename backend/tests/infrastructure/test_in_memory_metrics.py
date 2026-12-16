import logging
import threading
from datetime import UTC, datetime

from app.application.dto.observability import FailureEvent
from app.infrastructure.observability.metrics import InMemoryMetrics

HTTP = {"route": "/health", "method": "GET", "status_class": "2xx"}


def event(i: int = 0) -> FailureEvent:
    return FailureEvent(datetime(2026, 12, 16, tzinfo=UTC), f"req{i}", "/x", "GET", 500, "e", 1.0)


def counter(m: InMemoryMetrics, name: str, **labels: str) -> float | None:
    for s in m.summary().counters:
        if s.name == name and dict(s.labels) == labels:
            return s.value
    return None


def test_counter_and_gauge_round_trip():
    m = InMemoryMetrics(50)
    m.increment("http_requests_total", HTTP)
    m.increment("http_requests_total", HTTP, 2)
    m.set_gauge("queue_waiting", 3)
    m.set_gauge("queue_waiting", 1)
    assert counter(m, "http_requests_total", **HTTP) == 3
    gauges = {s.name: s.value for s in m.summary().gauges}
    assert gauges == {"queue_waiting": 1}


def test_unknown_metric_name_is_ignored_and_counted_in_errors():
    m = InMemoryMetrics(50)
    m.increment("not_in_the_catalogue")
    m.observe("nope", 1.0)
    s = m.summary()
    assert s.errors == 2 and not s.counters and not s.histograms


def test_wrong_label_names_are_ignored_and_counted():
    m = InMemoryMetrics(50)
    m.increment("http_requests_total", {"route": "/health"})
    m.increment("http_requests_total", {**HTTP, "extra": "x"})
    assert m.summary().errors == 2 and not m.summary().counters


def test_closed_label_value_outside_allowed_becomes_other():
    m = InMemoryMetrics(50)
    m.increment("requests_rejected_total", {"reason": "full"})
    m.increment("requests_rejected_total", {"reason": "<script>alert(1)</script>"})
    assert counter(m, "requests_rejected_total", reason="full") == 1
    assert counter(m, "requests_rejected_total", reason="other") == 1


def test_route_label_collapses_to_other_after_64_distinct_values():
    m = InMemoryMetrics(50)
    for i in range(100):
        m.increment("http_requests_total", {**HTTP, "route": f"/r{i}"})
    routes = {dict(s.labels)["route"] for s in m.summary().counters}
    assert len(routes) == 65 and "other" in routes
    assert counter(m, "http_requests_total", **{**HTTP, "route": "other"}) == 36
    m.increment("http_requests_total", {**HTTP, "route": "/r0"})  # an existing value still counts
    assert counter(m, "http_requests_total", **{**HTTP, "route": "/r0"}) == 2


def hist(m: InMemoryMetrics, name: str):
    return next(h.summary for h in m.summary().histograms if h.name == name)


def test_histogram_places_value_in_the_first_bucket_that_holds_it():
    m = InMemoryMetrics(50)
    for v in (1, 1.5, 600000, 700000):
        m.observe("queue_wait_ms", v)
    h = hist(m, "queue_wait_ms")
    cumulative = dict(h.buckets)
    assert h.count == 4 and h.sum == 1 + 1.5 + 600000 + 700000
    assert cumulative[1] == 1 and cumulative[2] == 2 and cumulative[500] == 2
    assert cumulative[600000] == 3  # 700000 is only in count and sum


def test_quantile_is_bucket_upper_bound_with_minimum_samples():
    m = InMemoryMetrics(50)
    for _ in range(4):
        m.observe("queue_wait_ms", 12)
    h = hist(m, "queue_wait_ms")
    assert h.p50.value is None and h.p50.reason == "insufficient_samples"
    assert (h.p50.n, h.p50.required_n) == (4, 5)
    m.observe("queue_wait_ms", 12)
    h = hist(m, "queue_wait_ms")
    assert h.p50.value == 20.0 and h.p50.reason is None and (h.p50.n, h.p50.required_n) == (5, 5)
    assert h.p95.value is None and h.p95.required_n == 20
    assert h.p99.required_n == 100
    assert h.method == "histogram_bucket_upper_bound"


def test_quantile_above_the_last_bucket_is_reported_as_above_range():
    m = InMemoryMetrics(50)
    for _ in range(5):
        m.observe("queue_wait_ms", 700000)
    h = hist(m, "queue_wait_ms")
    assert h.p50.value is None and h.p50.reason == "above_range"


def test_event_ring_is_newest_first_bounded_and_counts_dropped():
    m = InMemoryMetrics(10)
    for i in range(25):
        m.record_event(event(i))
    page = m.events(50)
    assert [e.request_id for e in page.items] == [f"req{i}" for i in range(24, 14, -1)]
    assert page.dropped == 15 and page.capacity == 10
    assert len(m.events(3).items) == 3


def test_event_strings_are_truncated():
    m = InMemoryMetrics(10)
    m.record_event(
        FailureEvent(datetime.now(UTC), "r" * 500, "/" + "x" * 500, "GET" * 20, 500, "c" * 500, 1.0)
    )
    e = m.events(1).items[0]
    assert len(e.request_id) <= 64 and len(e.route) <= 200 and len(e.method) <= 16
    assert e.error_code is not None and len(e.error_code) <= 64


def test_concurrent_updates_do_not_lose_counts():
    m = InMemoryMetrics(50)

    def work() -> None:
        for _ in range(1000):
            m.increment("http_requests_total", HTTP)
            m.observe("queue_wait_ms", 5)

    threads = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert counter(m, "http_requests_total", **HTTP) == 8000
    assert hist(m, "queue_wait_ms").count == 8000


def test_a_failing_internal_path_never_raises(monkeypatch, caplog):
    m = InMemoryMetrics(50)

    def boom(*_a, **_k):
        raise RuntimeError("secret-looking detail")

    monkeypatch.setattr(m, "_validate", boom)
    with caplog.at_level(logging.ERROR):
        for _ in range(3):
            m.increment("http_requests_total", HTTP)
            m.observe("queue_wait_ms", 1)
            m.set_gauge("queue_waiting", 1)
    assert m.summary().errors == 9
    logged = [r for r in caplog.records if r.getMessage() == "metrics_error"]
    assert len(logged) == 1 and logged[0].error_type == "RuntimeError"
    assert "secret-looking detail" not in caplog.text
