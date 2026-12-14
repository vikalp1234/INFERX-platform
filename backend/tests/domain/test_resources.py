import dataclasses

import pytest

from app.domain.benchmarks.resources import ResourceReading, summarize_readings

MB = 1024 * 1024


def reading(
    rss_mb: int,
    cpu: float | None,
    sys_cpu: float | None,
    avail_mb: int,
    *,
    total_mb: int = 16000,
    cpu_count: int = 8,
    threads: int = 10,
) -> ResourceReading:
    return ResourceReading(
        process_cpu_percent=cpu,
        process_rss_bytes=rss_mb * MB,
        process_threads=threads,
        system_cpu_percent=sys_cpu,
        system_ram_total_bytes=total_mb * MB,
        system_ram_available_bytes=avail_mb * MB,
        cpu_count=cpu_count,
    )


def test_three_readings_aggregate_by_hand() -> None:
    readings = [
        reading(100, None, None, 800),
        reading(300, 50.0, 10.0, 700),
        reading(200, 150.0, 30.0, 900),
    ]
    s = summarize_readings(readings, interval_ms=200)
    assert s is not None
    assert s.samples == 3
    assert s.interval_ms == 200
    assert (s.process_rss_mb_start, s.process_rss_mb_max, s.process_rss_mb_end) == (
        100.0,
        300.0,
        200.0,
    )
    assert s.process_cpu_percent_mean == 100.0
    assert s.process_cpu_percent_max == 150.0
    assert s.system_cpu_percent_mean == 20.0
    assert s.system_ram_available_mb_min == 700.0
    assert s.system_ram_total_mb == 16000.0
    assert s.cpu_count == 8
    assert s.gpu == "not captured"
    assert s.error is None


def test_single_reading_has_no_cpu_values() -> None:
    s = summarize_readings([reading(120, None, None, 500)], interval_ms=50)
    assert s is not None
    assert s.samples == 1
    assert s.process_cpu_percent_mean is None
    assert s.process_cpu_percent_max is None
    assert s.system_cpu_percent_mean is None
    assert s.process_rss_mb_start == s.process_rss_mb_max == s.process_rss_mb_end == 120.0


def test_empty_readings_give_none() -> None:
    assert summarize_readings([], interval_ms=200) is None
    assert summarize_readings([], interval_ms=200, error="RuntimeError") is None


def test_error_is_passed_through() -> None:
    s = summarize_readings([reading(1, None, None, 1)], interval_ms=200, error="RuntimeError")
    assert s is not None and s.error == "RuntimeError"


def test_bytes_to_mb_uses_1024_squared() -> None:
    r = ResourceReading(None, 1_572_864, 1, None, 3 * 1024**3, 2 * 1024**3, 4)
    s = summarize_readings([r], interval_ms=200)
    assert s is not None
    assert s.process_rss_mb_start == 1.5
    assert s.system_ram_total_mb == 3072.0
    assert s.system_ram_available_mb_min == 2048.0


def test_summary_and_reading_are_frozen() -> None:
    r = reading(1, None, None, 1)
    s = summarize_readings([r], interval_ms=200)
    assert s is not None
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.cpu_count = 2  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.samples = 2  # type: ignore[misc]
