"""Assemble the per-point results of one experiment run.

Nothing is recomputed: every statistic is the point record's own summary (percentile rules
unchanged). This use case only adds early-stop counts and comparability warnings. Warnings are
fixed texts that describe what differs; none of them speaks of significance or ranks results.
"""

from dataclasses import dataclass

from app.application.ports.outbound.benchmark_repository import BenchmarkRepository
from app.application.ports.outbound.experiment_repository import ExperimentRepository
from app.domain.benchmarks.benchmark import BenchmarkRecord
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from app.domain.exceptions import ExperimentNotFoundError, ExperimentRunNotFoundError
from app.domain.experiments.experiment import Experiment, ExperimentRun

_MIN_OBSERVATIONS = 3


@dataclass(frozen=True)
class PointResult:
    point_index: int
    label: str
    target_prompt_tokens: int | None
    record: BenchmarkRecord
    early_stop_runs: int  # observations with output_tokens < max_new_tokens
    kv_cache_estimate_bytes: int | None  # derived from model config, never measured


@dataclass(frozen=True)
class ExperimentResults:
    experiment: Experiment
    run: ExperimentRun
    points: tuple[PointResult, ...]
    warnings: tuple[str, ...]
    percentile_method: str


def _early_stops(record: BenchmarkRecord) -> int:
    limit = record.config.get("max_new_tokens")
    if not isinstance(limit, int):
        return 0
    return sum(1 for o in record.observations if o.output_tokens < limit)


class GetExperimentResults:
    def __init__(self, experiments: ExperimentRepository, benchmarks: BenchmarkRepository) -> None:
        self._experiments = experiments
        self._benchmarks = benchmarks

    def execute(self, experiment_id: str, run_id: str | None = None) -> ExperimentResults:
        experiment = self._experiments.get(experiment_id)
        if experiment is None:
            raise ExperimentNotFoundError("experiment not found")
        runs = self._experiments.list_runs(experiment_id)  # newest first
        if run_id is None:
            if not runs:
                raise ExperimentRunNotFoundError("experiment has no runs")
            run = runs[0]
        else:
            run = next((r for r in runs if r.run_id == run_id), None)  # type: ignore[assignment]
            if run is None:
                raise ExperimentRunNotFoundError("experiment run not found")
        records = self._benchmarks.list_for_run(run.run_id)
        targets = experiment.sweep_targets or ()
        points = tuple(
            PointResult(
                point_index=r.point_index if r.point_index is not None else i,
                label=r.point_label or f"point {i}",
                target_prompt_tokens=(
                    targets[r.point_index]
                    if r.point_index is not None and r.point_index < len(targets)
                    else None
                ),
                record=r,
                early_stop_runs=_early_stops(r),
                kv_cache_estimate_bytes=r.kv_cache_estimate_bytes,
            )
            for i, r in enumerate(records)
        )
        previous = self._previous_records(runs, run)
        return ExperimentResults(
            experiment, run, points, _warnings(run, points, previous), PERCENTILE_METHOD
        )

    def _previous_records(
        self, runs: list[ExperimentRun], run: ExperimentRun
    ) -> list[BenchmarkRecord]:
        older = [r for r in runs if r.created_at < run.created_at]
        return self._benchmarks.list_for_run(older[0].run_id) if older else []


def _warnings(
    run: ExperimentRun, points: tuple[PointResult, ...], previous: list[BenchmarkRecord]
) -> tuple[str, ...]:
    found: list[str] = []
    if run.status in ("failed", "cancelled"):
        found.append(
            f"run ended {run.status} after {run.points_done} of {run.points_planned} planned points"
        )
    for p in points:
        r = p.record
        if r.status == "failed":
            found.append(f"point {p.label} failed part-way; its observations are incomplete")
        elif r.status == "cancelled":
            found.append(f"point {p.label} was cancelled; its observations are incomplete")
        if len(r.observations) < _MIN_OBSERVATIONS:
            found.append(f"fewer than {_MIN_OBSERVATIONS} observations in point {p.label}")
        if p.early_stop_runs:
            found.append(
                f"early stop in point {p.label} ({p.early_stop_runs} of {len(r.observations)} "
                "runs ended before max_new_tokens)"
            )
        if p.target_prompt_tokens is not None and r.prompt_tokens != p.target_prompt_tokens:
            found.append(f"observed prompt tokens differ from the target in point {p.label}")
    records = [p.record for p in points]
    found.extend(_differences(records, "between points of this run"))
    if records and previous:
        found.extend(
            _differences([records[0], previous[0]], "from the previous run of this experiment")
        )
    return tuple(found)


def _differences(records: list[BenchmarkRecord], where: str) -> list[str]:
    if len(records) < 2:
        return []
    first = records[0]
    checks = (
        (any(dict(r.environment) != dict(first.environment) for r in records), "environment"),
        (any(r.protocol_version != first.protocol_version for r in records), "protocol version"),
        (any(r.revision != first.revision for r in records), "model revision"),
    )
    return [f"{what} differs {where}" for differs, what in checks if differs]
