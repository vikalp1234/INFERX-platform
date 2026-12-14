"""A point-in-time view of process and machine resources.

CPU percentages need two reads, so the probe is read twice 0.1 s apart and the second
reading is reported. Calls are serialised: psutil keeps the percentage baseline on shared
objects, so overlapping callers would corrupt each other's window.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.application.ports.outbound.resource_probe import ResourceProbePort
from app.domain.exceptions import ResourcesUnavailableError

logger = logging.getLogger(__name__)

WINDOW_S = 0.1
_MB = 1024 * 1024


@dataclass(frozen=True)
class ResourceSnapshot:
    taken_at: datetime
    process_cpu_percent: float
    process_rss_mb: float
    process_threads: int
    cpu_count: int
    system_cpu_percent: float
    ram_total_mb: float
    ram_available_mb: float
    gpu: Literal["not captured"] = "not captured"


class GetResourceSnapshot:
    def __init__(
        self,
        probe: ResourceProbePort,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._probe = probe
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()

    def execute(self) -> ResourceSnapshot:
        with self._lock:
            try:
                self._probe.read()  # baseline for the CPU percentages
                self._sleep(WINDOW_S)
                reading = self._probe.read()
            except Exception as exc:  # noqa: BLE001 - mapped to a controlled error
                logger.error("resource_snapshot_failed", extra={"error_type": type(exc).__name__})
                raise ResourcesUnavailableError("resources unavailable") from None
        return ResourceSnapshot(
            taken_at=self._clock(),
            process_cpu_percent=reading.process_cpu_percent or 0.0,
            process_rss_mb=reading.process_rss_bytes / _MB,
            process_threads=reading.process_threads,
            cpu_count=reading.cpu_count,
            system_cpu_percent=reading.system_cpu_percent or 0.0,
            ram_total_mb=reading.system_ram_total_bytes / _MB,
            ram_available_mb=reading.system_ram_available_bytes / _MB,
        )
