"""Behavior every ExperimentRepository implementation must satisfy."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.exceptions import DuplicateRunError, ExperimentRunNotFoundError
from app.domain.experiments.experiment import (
    SWEEP_FILLER,
    SWEEP_FILLER_VERSION,
    Experiment,
    ExperimentRun,
)

T0 = datetime(2026, 12, 14, 9, 0, 0, 123456, tzinfo=UTC)
CONFIG = {"max_new_tokens": 16, "temperature": 0.0, "top_k": None, "top_p": None,
          "repetition_penalty": 1.0, "seed": None}  # fmt: skip


def make_repeat(experiment_id="e1", offset_s=0, **over):
    fields = {
        "experiment_id": experiment_id,
        "name": "repeat-1",
        "question": "Is it stable?\nSecond line.",
        "kind": "repeat",
        "created_at": T0 + timedelta(seconds=offset_s),
        "warmup_runs": 1,
        "measured_runs": 25,
        "config": CONFIG,
        "prompt_sha256": "a" * 64,
        "prompt_chars": 24,
        "sweep_targets": None,
        "sweep_filler": None,
        "sweep_filler_version": None,
    }
    fields.update(over)
    return Experiment(**fields)


def make_sweep(experiment_id="s1", offset_s=0, **over):
    fields = {
        "kind": "context_sweep",
        "prompt_sha256": None,
        "prompt_chars": None,
        "sweep_targets": (16, 64, 256),
        "sweep_filler": SWEEP_FILLER,
        "sweep_filler_version": SWEEP_FILLER_VERSION,
    }
    fields.update(over)
    return make_repeat(experiment_id, offset_s, **fields)


def make_run(run_id="r1", experiment_id="e1", offset_s=0, **over):
    fields = {
        "run_id": run_id,
        "experiment_id": experiment_id,
        "created_at": T0 + timedelta(seconds=offset_s),
        "finished_at": None,
        "status": "running",
        "error_code": None,
        "points_planned": 3,
        "points_done": 0,
    }
    fields.update(over)
    return ExperimentRun(**fields)


class ExperimentRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    @pytest.fixture
    def repo(self, tmp_path):
        return self.make_repo(tmp_path)

    def test_roundtrip_repeat_and_sweep_definitions(self, repo):
        repeat, sweep = make_repeat(), make_sweep(offset_s=1)
        repo.add(repeat)
        repo.add(sweep)
        assert repo.get("e1") == repeat
        got = repo.get("s1")
        assert got == sweep and got.sweep_targets == (16, 64, 256)
        assert got.created_at.utcoffset() == timedelta(0)

    def test_unknown_get_is_none_and_duplicate_add_raises(self, repo):
        assert repo.get("nope") is None
        repo.add(make_repeat())
        with pytest.raises(DuplicateRunError):
            repo.add(make_repeat())

    def test_list_newest_first_with_paging_tie_break_and_count(self, repo):
        for i in range(3):
            repo.add(make_repeat(f"r{i}", offset_s=i))
        for eid in ("z", "y"):
            repo.add(make_repeat(eid, offset_s=10))
        assert [e.experiment_id for e in repo.list(10, 0)] == ["y", "z", "r2", "r1", "r0"]
        assert [e.experiment_id for e in repo.list(2, 2)] == ["r2", "r1"]
        assert repo.count() == 5

    def test_delete_removes_runs_and_reports_unknown(self, repo):
        repo.add(make_repeat())
        repo.add_run(make_run())
        assert repo.delete("e1") is True
        assert repo.get("e1") is None and repo.get_run("r1") is None
        assert repo.list_runs("e1") == []
        assert repo.delete("e1") is False

    def test_run_add_update_get_and_list_newest_first(self, repo):
        repo.add(make_repeat())
        repo.add_run(make_run("r1", offset_s=0))
        repo.add_run(make_run("r2", offset_s=5))
        assert repo.get_run("r1") == make_run("r1")
        done = replace(
            make_run("r1"), status="completed", points_done=3, finished_at=T0 + timedelta(seconds=9)
        )
        repo.update_run(done)
        assert repo.get_run("r1") == done
        assert [r.run_id for r in repo.list_runs("e1")] == ["r2", "r1"]
        assert repo.get_run("nope") is None

    def test_update_of_an_unknown_run_raises(self, repo):
        with pytest.raises(ExperimentRunNotFoundError):
            repo.update_run(make_run("ghost"))

    def test_mark_interrupted_changes_only_running_rows(self, repo):
        repo.add(make_repeat())
        repo.add_run(make_run("run-a", status="running"))
        repo.add_run(make_run("run-b", offset_s=1, status="completed", points_done=3))
        when = T0 + timedelta(hours=1)
        assert repo.mark_interrupted(when) == 1
        a, b = repo.get_run("run-a"), repo.get_run("run-b")
        assert (a.status, a.error_code, a.finished_at) == ("failed", "interrupted", when)
        assert (b.status, b.error_code) == ("completed", None)
        assert repo.mark_interrupted(when) == 0
