from typing import Protocol

from app.domain.benchmarks.resources import ResourceReading


class ResourceProbePort(Protocol):
    def read(self) -> ResourceReading:
        """One non-blocking reading of process and machine resources.

        CPU percentages are measured since the previous ``read()``; the first call
        returns ``None`` for them. Implementations must be safe to call from
        several threads. Must not import ML libraries.
        """
        ...
