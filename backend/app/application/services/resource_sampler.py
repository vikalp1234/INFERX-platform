"""Samples process and machine resources on a background thread while a block runs.

The sampler never lets a probe failure escape: exceptions are logged by type only
and recorded as ``ResourceSummary.error``. Only the reduced summary is kept.
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

from app.application.ports.outbound.resource_probe import ResourceProbePort
from app.domain.benchmarks.resources import ResourceReading, ResourceSummary, summarize_readings

logger = logging.getLogger(__name__)

SAMPLER_THREAD_NAME = "inferx-resource-sampler"


class SamplingWindow:
    def __init__(self, interval_ms: int) -> None:
        self._interval_ms = interval_ms
        self._readings: list[ResourceReading] = []
        self._error: str | None = None

    def _add(self, reading: ResourceReading) -> None:
        self._readings.append(reading)

    def _fail(self, exc: Exception) -> None:
        self._error = type(exc).__name__
        logger.warning("resource_sampling_failed", extra={"error_type": self._error})

    @property
    def _failed(self) -> bool:
        return self._error is not None

    def summary(self) -> ResourceSummary | None:
        """Valid once the ``with`` block has exited; ``None`` when nothing was sampled."""
        return summarize_readings(self._readings, self._interval_ms, error=self._error)


class ResourceSampler:
    def __init__(self, probe: ResourceProbePort, interval_ms: int) -> None:
        self._probe = probe
        self._interval_ms = interval_ms

    @property
    def enabled(self) -> bool:
        return self._interval_ms > 0

    @contextmanager
    def measure(self) -> Iterator[SamplingWindow]:
        window = SamplingWindow(self._interval_ms)
        if self._interval_ms <= 0:
            yield window
            return

        try:
            first = self._probe.read()
        except Exception as exc:  # noqa: BLE001 - sampling must never break the caller
            window._fail(exc)
            yield window
            return
        # CPU percentages on the first read cover whatever happened before the window
        # opened, so they are never used.
        window._add(replace(first, process_cpu_percent=None, system_cpu_percent=None))

        stop = threading.Event()

        def loop() -> None:
            while not stop.wait(self._interval_ms / 1000):
                try:
                    window._add(self._probe.read())
                except Exception as exc:  # noqa: BLE001
                    window._fail(exc)
                    return

        thread = threading.Thread(target=loop, name=SAMPLER_THREAD_NAME, daemon=True)
        thread.start()
        try:
            yield window
        finally:
            stop.set()
            thread.join(timeout=5)
            if not window._failed:
                try:
                    window._add(self._probe.read())
                except Exception as exc:  # noqa: BLE001
                    window._fail(exc)
