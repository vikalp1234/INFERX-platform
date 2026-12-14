from dataclasses import replace

import pytest

from app.application.use_cases.get_experiment_results import GetExperimentResults
from app.domain.benchmarks.statistics import PERCENTILE_METHOD
from app.domain.exceptions import ExperimentNotFoundError, ExperimentRunNotFoundError
from tests.application.experiment_fixtures import (
    later,
    make_point,
    make_run,
    make_sweep,
    obs,
)
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository


class Fx:
    def __init__(self):
        self.experiments = InMemoryExperimentRepository()
        self.benchmarks = InMemoryBenchmarkRepository()
        self.uc = GetExperimentResults(self.experiments, self.benchmarks)
        self.experiments.add(make_sweep("s1", sweep_targets=(16, 32, 64)))

    def run(self, run_id="r1", offset=0, status="completed", points=None, **over):
        fields = {"points_planned": 3, "points_done": 3, "status": status}
        fields.update(over)
        self.experiments.add_run(later(make_run(run_id, "s1", **fields), offset))
        for p in points if points is not None else self.clean_points(run_id):
            self.benchmarks.add(p)

    def clean_points(self, run_id):
        return [
            make_point(run_id, index=i, label=f"context={t} tokens", prompt_tokens=t, kv=t * 100,
                       config={"max_new_tokens": 16, "temperature": 0.0},
                       observations=obs(25, output_tokens=16))
            for i, t in enumerate((16, 32, 64))
        ]  # fmt: skip


@pytest.fixture
def fx():
    return Fx()


def test_clean_sweep_results_have_ordered_points_targets_and_no_warnings(fx):
    fx.run()
    res = fx.uc.execute("s1")
    assert [p.point_index for p in res.points] == [0, 1, 2]
    assert [p.target_prompt_tokens for p in res.points] == [16, 32, 64]
    assert [p.label for p in res.points] == [
        "context=16 tokens", "context=32 tokens", "context=64 tokens",
    ]  # fmt: skip
    assert [p.kv_cache_estimate_bytes for p in res.points] == [1600, 3200, 6400]
    assert [p.early_stop_runs for p in res.points] == [0, 0, 0]
    assert res.warnings == () and res.percentile_method == PERCENTILE_METHOD
    assert res.run.run_id == "r1" and res.experiment.experiment_id == "s1"


def test_repeat_results_have_no_target(fx):
    from tests.application.experiment_fixtures import make_repeat

    fx.experiments.add(make_repeat("e1"))
    fx.experiments.add_run(
        make_run("rr", "e1", points_planned=1, points_done=1, status="completed")
    )
    fx.benchmarks.add(make_point("rr", "e1", 0, "repeat", prompt_tokens=5, kv=None))
    (point,) = fx.uc.execute("e1").points
    assert point.target_prompt_tokens is None and point.kv_cache_estimate_bytes is None


def test_latest_run_is_the_default_and_run_id_selects_explicitly(fx):
    fx.run("old", offset=0)
    fx.run("new", offset=100)
    assert fx.uc.execute("s1").run.run_id == "new"
    assert fx.uc.execute("s1", "old").run.run_id == "old"


def test_unknown_experiment_unknown_run_other_experiments_run_and_no_runs_are_404(fx):
    with pytest.raises(ExperimentRunNotFoundError):
        fx.uc.execute("s1")  # no runs yet
    with pytest.raises(ExperimentNotFoundError):
        fx.uc.execute("nope")
    fx.run()
    with pytest.raises(ExperimentRunNotFoundError):
        fx.uc.execute("s1", "ghost")
    from tests.application.experiment_fixtures import make_repeat

    fx.experiments.add(make_repeat("e2"))
    with pytest.raises(ExperimentRunNotFoundError):
        fx.uc.execute("e2", "r1")  # r1 belongs to s1


def test_early_stops_are_counted_from_output_tokens_below_max_new_tokens(fx):
    points = fx.clean_points("r1")
    points[1] = replace(points[1], observations=obs(20, output_tokens=16) + obs(5, output_tokens=7))
    fx.run(points=points)
    res = fx.uc.execute("s1")
    assert [p.early_stop_runs for p in res.points] == [0, 5, 0]
    assert "early stop in point context=32 tokens (5 of 25 runs ended before max_new_tokens)" in (
        res.warnings
    )


def test_failed_and_cancelled_points_and_a_stopped_run_warn(fx):
    points = fx.clean_points("r1")
    points[1] = replace(points[1], status="failed", error_code="inference_failed")
    points[2] = replace(points[2], status="cancelled")
    fx.run(status="failed", points_done=1, error_code="inference_failed", points=points)
    w = fx.uc.execute("s1").warnings
    assert "point context=32 tokens failed part-way; its observations are incomplete" in w
    assert "point context=64 tokens was cancelled; its observations are incomplete" in w
    assert "run ended failed after 1 of 3 planned points" in w


def test_a_run_that_stopped_before_any_point_still_renders(fx):
    fx.run(status="failed", points_done=0, error_code="model_not_loaded", points=[])
    res = fx.uc.execute("s1")
    assert res.points == () and "run ended failed after 0 of 3 planned points" in res.warnings


def test_few_observations_and_observed_tokens_below_target_warn(fx):
    points = fx.clean_points("r1")
    points[0] = replace(points[0], observations=obs(2))
    points[2] = replace(points[2], prompt_tokens=63)
    fx.run(points=points)
    w = fx.uc.execute("s1").warnings
    assert "fewer than 3 observations in point context=16 tokens" in w
    assert "observed prompt tokens differ from the target in point context=64 tokens" in w


def test_environment_protocol_or_revision_differing_between_points_warn(fx):
    points = fx.clean_points("r1")
    points[1] = replace(
        points[1],
        environment={"device": "gpu"},
        protocol_version="inferx-bench-1",
        revision="x" * 40,
    )
    fx.run(points=points)
    w = fx.uc.execute("s1").warnings
    assert "environment differs between points of this run" in w
    assert "protocol version differs between points of this run" in w
    assert "model revision differs between points of this run" in w


def test_comparison_with_the_previous_run_of_the_same_experiment(fx):
    fx.run("old", offset=0)
    new_points = [
        replace(
            p, environment={"device": "gpu"}, protocol_version="inferx-bench-1", revision="y" * 40
        )
        for p in fx.clean_points("new")
    ]
    fx.run("new", offset=100, points=new_points)
    w = fx.uc.execute("s1").warnings
    assert "environment differs from the previous run of this experiment" in w
    assert "protocol version differs from the previous run of this experiment" in w
    assert "model revision differs from the previous run of this experiment" in w
    assert not any("previous run" in x for x in fx.uc.execute("s1", "old").warnings)


def test_an_identical_previous_run_adds_no_warning(fx):
    fx.run("old", offset=0)
    fx.run("new", offset=100)
    assert fx.uc.execute("s1").warnings == ()
