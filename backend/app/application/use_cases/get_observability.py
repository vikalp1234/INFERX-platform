from app.application.dto.observability import EventPage, ObservabilitySummary
from app.application.ports.outbound.metrics import MetricsReaderPort


class GetObservability:
    """Read-only view of the in-process metrics. Resets with the process."""

    def __init__(self, reader: MetricsReaderPort) -> None:
        self._reader = reader

    def summary(self) -> ObservabilitySummary:
        return self._reader.summary()

    def events(self, limit: int) -> EventPage:
        return self._reader.events(limit)
