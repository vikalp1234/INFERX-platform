from __future__ import annotations

from typing import Protocol

from app.application.dto.baseline import Baseline


class BaselineRepository(Protocol):
    """Durable store of named baselines (a name pointing at a benchmark record ID).

    Contract: ``put`` creates or replaces; ``list`` is newest first (ties by name); any storage
    failure raises ``PersistenceUnavailableError`` without exposing internals.
    """

    def put(self, baseline: Baseline) -> None: ...

    def get(self, name: str) -> Baseline | None: ...

    def list(self) -> list[Baseline]: ...

    def delete(self, name: str) -> bool: ...

    def count(self) -> int: ...
