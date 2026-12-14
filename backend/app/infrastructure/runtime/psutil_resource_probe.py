import threading

import psutil

from app.domain.benchmarks.resources import ResourceReading


class PsutilResourceProbe:
    """Reads this process and the machine through psutil. CPU percentages are measured
    since the previous call, so the first call returns ``None`` for them; calls are
    serialised because psutil keeps that state on the shared objects."""

    def __init__(self) -> None:
        self._process = psutil.Process()
        self._lock = threading.Lock()
        self._primed = False

    def read(self) -> ResourceReading:
        with self._lock:
            process_cpu: float | None = self._process.cpu_percent(interval=None)
            system_cpu: float | None = psutil.cpu_percent(interval=None)
            if not self._primed:
                # psutil's first percentage has no baseline and is meaningless.
                process_cpu = system_cpu = None
                self._primed = True
            memory = psutil.virtual_memory()
            return ResourceReading(
                process_cpu_percent=process_cpu,
                process_rss_bytes=int(self._process.memory_info().rss),
                process_threads=int(self._process.num_threads()),
                system_cpu_percent=system_cpu,
                system_ram_total_bytes=int(memory.total),
                system_ram_available_bytes=int(memory.available),
                cpu_count=psutil.cpu_count() or 1,
            )
