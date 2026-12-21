from app.application.dto.baseline import Baseline
from app.domain.exceptions import PersistenceUnavailableError


class InMemoryBaselineRepository:
    """Test double with the same contract as the SQLAlchemy repository."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self._rows: dict[str, Baseline] = {}

    def _check(self) -> None:
        if self.fail:
            raise PersistenceUnavailableError("baseline store unavailable")

    def put(self, baseline: Baseline) -> None:
        self._check()
        self._rows[baseline.name] = baseline

    def get(self, name: str) -> Baseline | None:
        self._check()
        return self._rows.get(name)

    def list(self) -> list[Baseline]:
        self._check()
        ordered = sorted(self._rows.values(), key=lambda b: b.name)  # name ascending
        return sorted(ordered, key=lambda b: b.created_at, reverse=True)

    def delete(self, name: str) -> bool:
        self._check()
        return self._rows.pop(name, None) is not None

    def count(self) -> int:
        self._check()
        return len(self._rows)
