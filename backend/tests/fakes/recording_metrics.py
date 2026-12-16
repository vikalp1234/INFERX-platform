from collections.abc import Mapping
from typing import Any

from app.application.dto.observability import FailureEvent


class RecordingMetrics:
    """MetricsPort test double that keeps every call, in order."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any, dict[str, str]]] = []
        self.events: list[FailureEvent] = []

    def increment(self, name: str, labels: Mapping[str, str] | None = None, value: int = 1) -> None:
        self.calls.append(("increment", name, value, dict(labels or {})))

    def set_gauge(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        self.calls.append(("gauge", name, value, dict(labels or {})))

    def observe(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        self.calls.append(("observe", name, value, dict(labels or {})))

    def record_event(self, event: FailureEvent) -> None:
        self.events.append(event)

    # -- helpers for assertions -----------------------------------------------------------
    def count(self, name: str, **labels: str) -> int:
        return sum(
            c[2] for c in self.calls if c[0] == "increment" and c[1] == name and c[3] == labels
        )

    def observed(self, name: str, **labels: str) -> list[float]:
        return [c[2] for c in self.calls if c[0] == "observe" and c[1] == name and c[3] == labels]

    def last_gauge(self, name: str) -> float | None:
        values = [c[2] for c in self.calls if c[0] == "gauge" and c[1] == name]
        return values[-1] if values else None

    def everything(self) -> str:
        return repr((self.calls, self.events))
