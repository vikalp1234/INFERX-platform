import threading

import pytest

from app.application.services.request_gate import GateConfig, RequestGate
from app.domain.exceptions import OverloadedError, RequestCancelledError
from tests.application.test_request_gate import start_waiter, wait_until
from tests.fakes.recording_metrics import RecordingMetrics


def gate(m, max_concurrent=1, max_waiting=1, wait_timeout_s=2.0):
    return RequestGate(GateConfig(max_concurrent, max_waiting, wait_timeout_s), metrics=m)


def at_zero(m):
    return m.last_gauge("queue_running") == 0 and m.last_gauge("queue_waiting") == 0


def test_gauges_follow_running_and_waiting_and_return_to_zero_after_every_exit():
    # success
    m = RecordingMetrics()
    g = gate(m)
    with g.acquire():
        assert m.last_gauge("queue_running") == 1
    assert at_zero(m)

    # an exception inside the slot
    m = RecordingMetrics()
    g = gate(m)
    with pytest.raises(RuntimeError), g.acquire():
        raise RuntimeError("boom")
    assert at_zero(m)

    # full rejection (no waiting room)
    m = RecordingMetrics()
    g = gate(m, max_waiting=0)
    holder = g.acquire()
    with pytest.raises(OverloadedError):
        g.acquire()
    holder.release()
    assert at_zero(m)

    # wait timeout
    m = RecordingMetrics()
    g = gate(m, wait_timeout_s=0.1)
    holder = g.acquire()
    with pytest.raises(OverloadedError):
        g.acquire()
    holder.release()
    assert at_zero(m)

    # cancelled while queued
    m = RecordingMetrics()
    g = gate(m)
    holder = g.acquire()
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RequestCancelledError):
        g.acquire(cancel)
    holder.release()
    assert at_zero(m)


def test_queue_waiting_gauge_reaches_one_while_a_request_waits():
    m = RecordingMetrics()
    g = gate(m)
    holder = g.acquire()
    thread, acquired, release, _ = start_waiter(g)
    assert wait_until(lambda: m.last_gauge("queue_waiting") == 1)
    holder.release()
    assert acquired.wait(2)
    release.set()
    thread.join(2)
    assert at_zero(m)


def test_wait_is_observed_only_for_requests_that_waited():
    m = RecordingMetrics()
    g = gate(m)
    with g.acquire():
        pass
    assert m.observed("queue_wait_ms") == []
    holder = g.acquire()
    thread, acquired, release, _ = start_waiter(g)
    assert wait_until(lambda: g.waiting == 1)
    holder.release()
    assert acquired.wait(2)
    release.set()
    thread.join(2)
    [waited] = m.observed("queue_wait_ms")
    assert waited >= 0


def test_rejection_reasons_are_exact():
    m = RecordingMetrics()
    g = gate(m, max_waiting=0)
    holder = g.acquire()
    with pytest.raises(OverloadedError):
        g.acquire()
    with pytest.raises(OverloadedError):
        g.check_capacity()
    assert m.count("requests_rejected_total", reason="full") == 2
    holder.release()

    m = RecordingMetrics()
    g = gate(m, wait_timeout_s=0.1)
    holder = g.acquire()
    with pytest.raises(OverloadedError):
        g.acquire()
    assert m.count("requests_rejected_total", reason="wait_timeout") == 1
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RequestCancelledError):
        g.acquire(cancel)
    assert m.count("requests_rejected_total", reason="cancelled_while_queued") == 1
    holder.release()
