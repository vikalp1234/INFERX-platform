from datetime import UTC, datetime, timedelta

from app.application.dto.benchmark_job import JobView

T0 = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


def job(job_id="j1", status="queued", minutes=0, **kw):
    base = dict(
        job_id=job_id,
        status=status,
        created_at=T0 + timedelta(minutes=minutes),
        label=None,
        completed_runs=0,
        total_runs=3,
        benchmark_id=None,
        error_code=None,
        attempts=0,
        finished_at=None,
    )
    return JobView(**{**base, **kw})


class BenchmarkJobRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    def test_round_trip_and_update(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.add(job("a"))
        done = job(
            "a",
            "completed",
            completed_runs=3,
            attempts=1,
            benchmark_id="b1",
            finished_at=T0 + timedelta(minutes=1),
        )
        repo.update(done)
        assert repo.get("a") == done
        assert repo.get("missing") is None

    def test_list_is_newest_first_and_limited(self, tmp_path):
        repo = self.make_repo(tmp_path)
        for i, name in enumerate(["a", "b", "c"]):
            repo.add(job(name, minutes=i))
        assert [j.job_id for j in repo.list(2)] == ["c", "b"]

    def test_mark_interrupted_only_touches_queued_and_running(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.add(job("q", "queued"))
        repo.add(job("r", "running"))
        repo.add(job("d", "completed"))
        when = T0 + timedelta(hours=1)
        assert repo.mark_interrupted(when) == 2
        for name in ("q", "r"):
            row = repo.get(name)
            assert (row.status, row.error_code, row.finished_at) == ("failed", "interrupted", when)
        assert repo.get("d").status == "completed"
