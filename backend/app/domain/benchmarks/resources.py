"""Resource readings taken while a benchmark runs, and their reduction to a summary.

Pure domain code: no psutil, no threads. Only the summary is ever stored; a time
series of readings is deliberately not kept.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

_MB = 1024 * 1024


@dataclass(frozen=True)
class ResourceReading:
    """One probe read. CPU percentages are since the previous read, so the very
    first read of a probe has ``None`` there."""

    process_cpu_percent: float | None
    process_rss_bytes: int
    process_threads: int
    system_cpu_percent: float | None
    system_ram_total_bytes: int
    system_ram_available_bytes: int
    cpu_count: int


@dataclass(frozen=True)
class ResourceSummary:
    interval_ms: int
    samples: int
    process_cpu_percent_mean: float | None
    process_cpu_percent_max: float | None
    process_rss_mb_start: float
    process_rss_mb_max: float
    process_rss_mb_end: float
    system_cpu_percent_mean: float | None
    system_ram_total_mb: float
    system_ram_available_mb_min: float
    cpu_count: int
    gpu: Literal["not captured"]
    error: str | None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarize_readings(
    readings: Sequence[ResourceReading], interval_ms: int, error: str | None = None
) -> ResourceSummary | None:
    """Reduce readings to a summary; ``None`` when there are no readings at all."""
    if not readings:
        return None
    process_cpu = [r.process_cpu_percent for r in readings if r.process_cpu_percent is not None]
    system_cpu = [r.system_cpu_percent for r in readings if r.system_cpu_percent is not None]
    rss = [r.process_rss_bytes / _MB for r in readings]
    last = readings[-1]
    return ResourceSummary(
        interval_ms=interval_ms,
        samples=len(readings),
        process_cpu_percent_mean=_mean(process_cpu),
        process_cpu_percent_max=max(process_cpu) if process_cpu else None,
        process_rss_mb_start=rss[0],
        process_rss_mb_max=max(rss),
        process_rss_mb_end=rss[-1],
        system_cpu_percent_mean=_mean(system_cpu),
        system_ram_total_mb=last.system_ram_total_bytes / _MB,
        system_ram_available_mb_min=min(r.system_ram_available_bytes for r in readings) / _MB,
        cpu_count=last.cpu_count,
        gpu="not captured",
        error=error,
    )
