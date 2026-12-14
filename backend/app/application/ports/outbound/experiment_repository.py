from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.domain.experiments.experiment import Experiment, ExperimentRun


class ExperimentRepository(Protocol):
    """Durable store of experiment definitions and their run rows.

    Contract: ``add``/``add_run`` of an existing ID raise ``DuplicateRunError``; ``list`` and
    ``list_runs`` are newest first (ties by ID); ``update_run`` of an unknown run raises
    ``ExperimentRunNotFoundError``; ``delete`` also removes the experiment's run rows (its
    point records are removed through ``BenchmarkRepository.delete_for_experiment``); any
    storage failure raises ``PersistenceUnavailableError`` without exposing internals.
    """

    def add(self, experiment: Experiment) -> None: ...

    def get(self, experiment_id: str) -> Experiment | None: ...

    def list(self, limit: int, offset: int) -> list[Experiment]: ...

    def count(self) -> int: ...

    def delete(self, experiment_id: str) -> bool: ...

    def add_run(self, run: ExperimentRun) -> None: ...

    def update_run(self, run: ExperimentRun) -> None: ...

    def get_run(self, run_id: str) -> ExperimentRun | None: ...

    def list_runs(self, experiment_id: str) -> list[ExperimentRun]: ...

    def mark_interrupted(self, finished_at: datetime) -> int:
        """Turn every ``running`` row into ``failed`` / ``interrupted``; return how many."""
        ...
