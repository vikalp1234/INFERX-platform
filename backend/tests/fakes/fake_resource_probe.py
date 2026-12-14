import threading

from app.domain.benchmarks.resources import ResourceReading

MB = 1024 * 1024


def make_reading(
    rss_mb: int = 100,
    cpu: float | None = 50.0,
    sys_cpu: float | None = 10.0,
    avail_mb: int = 800,
) -> ResourceReading:
    return ResourceReading(
        process_cpu_percent=cpu,
        process_rss_bytes=rss_mb * MB,
        process_threads=4,
        system_cpu_percent=sys_cpu,
        system_ram_total_bytes=16000 * MB,
        system_ram_available_bytes=avail_mb * MB,
        cpu_count=8,
    )


class FakeResourceProbe:
    """Scripted probe. ``raise_at`` is the 1-based read number that raises (None: never);
    ``raise_always`` makes every read raise. Records every call and detects re-entrancy."""

    def __init__(
        self,
        readings: list[ResourceReading] | None = None,
        raise_at: int | None = None,
        raise_always: bool = False,
        message: str = "secret-probe-detail",
        events: list[str] | None = None,
    ) -> None:
        self._readings = readings
        self._raise_at = raise_at
        self._raise_always = raise_always
        self._message = message
        self.calls = 0
        self.events: list[str] = events if events is not None else []
        self.overlap_detected = False
        self._inside = threading.Lock()

    def read(self) -> ResourceReading:
        if not self._inside.acquire(blocking=False):
            self.overlap_detected = True
            self._inside.acquire()
        try:
            self.calls += 1
            self.events.append("read")
            if self._raise_always or self.calls == self._raise_at:
                raise RuntimeError(self._message)
            if self._readings is not None:
                return self._readings[min(self.calls - 1, len(self._readings) - 1)]
            return make_reading(rss_mb=100 + self.calls, cpu=float(self.calls * 10))
        finally:
            self._inside.release()
