"""Bounded admission control: at most N running requests, at most M waiting.

Bounds work inside this process only; scaling across processes arrives with workers (v2.3.x).
Lifecycle: queued -> running -> released. A request that finds the waiting room full, or
that waits longer than ``wait_timeout_s``, is rejected with ``OverloadedError``.
"""

import threading
import time
from dataclasses import dataclass

from app.application.ports.outbound.metrics import MetricsPort, NoopMetrics
from app.domain.exceptions import OverloadedError, RequestCancelledError

_CANCEL_POLL_S = 0.05


@dataclass(frozen=True)
class GateConfig:
    max_concurrent: int
    max_waiting: int
    wait_timeout_s: float


class GateSlot:
    """A held slot. ``release`` is idempotent."""

    def __init__(self, gate: "RequestGate") -> None:
        self._gate = gate
        self._released = False
        self._lock = threading.Lock()

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        self._gate._release()

    def __enter__(self) -> "GateSlot":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()


class RequestGate:
    def __init__(self, config: GateConfig, metrics: MetricsPort | None = None) -> None:
        self._config = config
        self._metrics: MetricsPort = metrics or NoopMetrics()
        self._cond = threading.Condition()
        self._running = 0
        self._waiting = 0

    @property
    def running(self) -> int:
        with self._cond:
            return self._running

    @property
    def waiting(self) -> int:
        with self._cond:
            return self._waiting

    def _publish(self) -> None:
        """Report depth. Called with the condition held, after every change."""
        self._metrics.set_gauge("queue_running", self._running)
        self._metrics.set_gauge("queue_waiting", self._waiting)

    def _reject(self, reason: str) -> None:
        self._metrics.increment("requests_rejected_total", {"reason": reason})

    def check_capacity(self) -> None:
        """Fail fast if a new request would be rejected right now (best effort)."""
        with self._cond:
            if self._running >= self._config.max_concurrent and (
                self._waiting >= self._config.max_waiting
            ):
                self._reject("full")
                raise OverloadedError("server is at capacity")

    def acquire(self, cancel: threading.Event | None = None) -> GateSlot:
        """Take a slot, waiting in the bounded room. A set ``cancel`` event ends the wait."""
        with self._cond:
            if self._running < self._config.max_concurrent:
                self._running += 1
                self._publish()
                return GateSlot(self)
            if self._waiting >= self._config.max_waiting:
                self._reject("full")
                raise OverloadedError("server is at capacity")
            self._waiting += 1
            self._publish()
            queued_at = time.monotonic()
            deadline = queued_at + self._config.wait_timeout_s
            try:
                while True:
                    if self._running < self._config.max_concurrent:
                        break
                    if cancel is not None and cancel.is_set():
                        self._reject("cancelled_while_queued")
                        raise RequestCancelledError("request cancelled while queued")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        self._reject("wait_timeout")
                        raise OverloadedError("timed out waiting for capacity")
                    self._cond.wait(min(remaining, _CANCEL_POLL_S))
            finally:
                self._waiting -= 1
                self._publish()
            self._running += 1
            self._publish()
            self._metrics.observe("queue_wait_ms", (time.monotonic() - queued_at) * 1000)
            return GateSlot(self)

    def _release(self) -> None:
        with self._cond:
            self._running -= 1
            self._publish()
            self._cond.notify()
