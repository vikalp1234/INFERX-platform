"""Metrics port. Names and label values come from a fixed catalogue owned by the
implementation; callers never pass request content (prompts, datasets, outputs, raw paths)."""

from collections.abc import Mapping
from typing import Protocol

from app.application.dto.observability import EventPage, FailureEvent, ObservabilitySummary


class MetricsPort(Protocol):
    def increment(
        self, name: str, labels: Mapping[str, str] | None = None, value: int = 1
    ) -> None: ...

    def set_gauge(
        self, name: str, value: float, labels: Mapping[str, str] | None = None
    ) -> None: ...

    def observe(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None: ...

    def record_event(self, event: FailureEvent) -> None: ...


class MetricsReaderPort(Protocol):
    def summary(self) -> ObservabilitySummary: ...

    def events(self, limit: int) -> EventPage: ...


class NoopMetrics:
    """The default: every call does nothing, so instrumented code needs no ``if metrics``."""

    def increment(self, name: str, labels: Mapping[str, str] | None = None, value: int = 1) -> None:
        return None

    def set_gauge(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        return None

    def observe(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> None:
        return None

    def record_event(self, event: FailureEvent) -> None:
        return None
