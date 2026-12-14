from datetime import UTC, datetime

import pytest

from app.application.use_cases.get_resource_snapshot import GetResourceSnapshot
from app.domain.exceptions import ResourcesUnavailableError
from tests.fakes.fake_resource_probe import FakeResourceProbe, make_reading

NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)


def make(probe, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return GetResourceSnapshot(probe, sleep=sleeps.append, clock=lambda: NOW), sleeps


def test_two_reads_one_sleep_values_from_the_second_read_and_gpu_not_captured():
    probe = FakeResourceProbe(
        [
            make_reading(rss_mb=1, cpu=None, sys_cpu=None),
            make_reading(rss_mb=512, cpu=75.0, sys_cpu=33.0, avail_mb=2048),
        ]
    )
    uc, sleeps = make(probe)
    snap = uc.execute()
    assert probe.calls == 2 and sleeps == [0.1]
    assert snap.taken_at == NOW
    assert snap.process_cpu_percent == 75.0 and snap.system_cpu_percent == 33.0
    assert snap.process_rss_mb == 512.0 and snap.process_threads == 4
    assert snap.ram_total_mb == 16000.0 and snap.ram_available_mb == 2048.0
    assert snap.cpu_count == 8 and snap.gpu == "not captured"


def test_none_cpu_on_the_second_read_is_reported_as_zero_not_invented():
    probe = FakeResourceProbe([make_reading(), make_reading(cpu=None, sys_cpu=None)])
    snap = make(probe)[0].execute()
    assert snap.process_cpu_percent == 0.0 and snap.system_cpu_percent == 0.0


def test_probe_failure_becomes_a_controlled_error_without_the_exception_text():
    uc, _ = make(FakeResourceProbe(raise_at=2))
    with pytest.raises(ResourcesUnavailableError) as info:
        uc.execute()
    assert "secret-probe-detail" not in str(info.value)
