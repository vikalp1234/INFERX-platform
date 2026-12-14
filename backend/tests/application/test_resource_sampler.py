import logging
import threading
import time

import pytest

from app.application.services.resource_sampler import SAMPLER_THREAD_NAME, ResourceSampler
from tests.fakes.fake_resource_probe import FakeResourceProbe, make_reading


def sampler_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == SAMPLER_THREAD_NAME]


def test_window_collects_enter_periodic_and_exit_reads():
    probe = FakeResourceProbe()
    sampler = ResourceSampler(probe, interval_ms=10)
    with sampler.measure() as window:
        time.sleep(0.15)
    summary = window.summary()
    assert summary is not None
    assert summary.samples >= 5
    assert summary.samples == probe.calls
    assert summary.interval_ms == 10
    assert summary.gpu == "not captured"
    assert summary.error is None


def test_window_shorter_than_interval_has_two_samples():
    probe = FakeResourceProbe()
    sampler = ResourceSampler(probe, interval_ms=5000)
    with sampler.measure() as window:
        pass
    summary = window.summary()
    assert summary is not None
    assert summary.samples == 2


def test_first_reading_cpu_is_discarded_even_if_probe_supplies_it():
    # a shared probe would hand back a long-idle average on the priming read
    readings = [make_reading(cpu=999.0, sys_cpu=99.0), make_reading(cpu=20.0, sys_cpu=40.0)]
    probe = FakeResourceProbe(readings)
    with ResourceSampler(probe, interval_ms=5000).measure() as window:
        pass
    summary = window.summary()
    assert summary is not None
    assert summary.process_cpu_percent_mean == 20.0
    assert summary.process_cpu_percent_max == 20.0
    assert summary.system_cpu_percent_mean == 40.0


def test_probe_failing_mid_run_keeps_earlier_samples_and_names_only_the_type(caplog):
    probe = FakeResourceProbe(raise_at=3)
    sampler = ResourceSampler(probe, interval_ms=10)
    with caplog.at_level(logging.DEBUG), sampler.measure() as window:
        time.sleep(0.15)
    summary = window.summary()
    assert summary is not None
    assert summary.samples == 2
    assert summary.error == "RuntimeError"
    assert "secret-probe-detail" not in repr(summary)
    assert "secret-probe-detail" not in caplog.text
    assert "resource_sampling_failed" in caplog.text
    assert probe.calls == 3  # no further reads after the failure, not even at exit
    assert sampler_threads() == []


def test_probe_failing_on_first_read_gives_no_summary_and_starts_no_thread(caplog):
    probe = FakeResourceProbe(raise_always=True)
    with caplog.at_level(logging.DEBUG), ResourceSampler(probe, interval_ms=10).measure() as w:
        assert sampler_threads() == []
    assert w.summary() is None
    assert "secret-probe-detail" not in caplog.text
    assert "resource_sampling_failed" in caplog.text


def test_probe_failing_only_on_exit_read_keeps_samples_and_sets_error():
    probe = FakeResourceProbe(raise_at=2)
    with ResourceSampler(probe, interval_ms=5000).measure() as window:
        pass
    summary = window.summary()
    assert summary is not None
    assert summary.samples == 1
    assert summary.error == "RuntimeError"


def test_thread_is_gone_after_exit_and_when_the_body_raises():
    sampler = ResourceSampler(FakeResourceProbe(), interval_ms=10)
    with sampler.measure() as window:
        assert len(sampler_threads()) == 1
    assert sampler_threads() == []
    assert window.summary() is not None
    with pytest.raises(ValueError), sampler.measure() as window2:
        raise ValueError("boom")
    assert sampler_threads() == []
    assert window2.summary() is not None  # partial window is still summarised


def test_sampler_thread_is_a_daemon():
    with ResourceSampler(FakeResourceProbe(), interval_ms=10).measure():
        (thread,) = sampler_threads()
        assert thread.daemon is True


def test_interval_zero_is_a_noop_without_a_thread():
    probe = FakeResourceProbe()
    with ResourceSampler(probe, interval_ms=0).measure() as window:
        assert sampler_threads() == []
    assert window.summary() is None
    assert probe.calls == 0


def test_many_back_to_back_windows_leave_no_threads():
    sampler = ResourceSampler(FakeResourceProbe(), interval_ms=5000)
    for _ in range(200):
        with sampler.measure():
            pass
    assert sampler_threads() == []
