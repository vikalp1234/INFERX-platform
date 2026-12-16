from datetime import UTC, datetime

from app.application.dto.observability import FailureEvent
from app.application.ports.outbound.metrics import NoopMetrics


def test_noop_metrics_accepts_every_call():
    m = NoopMetrics()
    m.increment("anything", {"a": "b"}, 3)
    m.set_gauge("anything", 1.5)
    m.observe("anything", 2.0, None)
    m.record_event(FailureEvent(datetime.now(UTC), "r", "/x", "GET", 500, "internal_error", 1.0))
