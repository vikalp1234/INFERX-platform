from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from app.domain.exceptions import DuplicateRunError, ExperimentRunNotFoundError
from app.domain.experiments.experiment import Experiment, ExperimentRun


class InMemoryExperimentRepository:
    def __init__(self) -> None:
        self._experiments: dict[str, Experiment] = {}
        self._runs: dict[str, ExperimentRun] = {}

    def add(self, experiment: Experiment) -> None:
        if experiment.experiment_id in self._experiments:
            raise DuplicateRunError("experiment already exists")
        self._experiments[experiment.experiment_id] = experiment

    def get(self, experiment_id: str) -> Experiment | None:
        return self._experiments.get(experiment_id)

    def list(self, limit: int, offset: int) -> list[Experiment]:
        rows = sorted(
            self._experiments.values(), key=lambda e: (-e.created_at.timestamp(), e.experiment_id)
        )
        return rows[offset : offset + limit]

    def count(self) -> int:
        return len(self._experiments)

    def delete(self, experiment_id: str) -> bool:
        existed = self._experiments.pop(experiment_id, None) is not None
        for run_id in [r for r, v in self._runs.items() if v.experiment_id == experiment_id]:
            del self._runs[run_id]
        return existed

    def add_run(self, run: ExperimentRun) -> None:
        if run.run_id in self._runs:
            raise DuplicateRunError("experiment run already exists")
        self._runs[run.run_id] = run

    def update_run(self, run: ExperimentRun) -> None:
        if run.run_id not in self._runs:
            raise ExperimentRunNotFoundError("experiment run not found")
        self._runs[run.run_id] = run

    def get_run(self, run_id: str) -> ExperimentRun | None:
        return self._runs.get(run_id)

    def list_runs(self, experiment_id: str) -> list[ExperimentRun]:
        rows = [r for r in self._runs.values() if r.experiment_id == experiment_id]
        return sorted(rows, key=lambda r: (-r.created_at.timestamp(), r.run_id))

    def mark_interrupted(self, finished_at: datetime) -> int:
        running = [r for r in self._runs.values() if r.status == "running"]
        for r in running:
            self._runs[r.run_id] = replace(
                r, status="failed", error_code="interrupted", finished_at=finished_at
            )
        return len(running)
