from datetime import UTC, datetime, timedelta

from app.application.dto.baseline import Baseline

T0 = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def baseline(name="main", benchmark_id="b1", minutes=0):
    return Baseline(
        name=name, benchmark_id=benchmark_id, created_at=T0 + timedelta(minutes=minutes)
    )


class BaselineRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    def test_put_then_get_round_trips(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.put(baseline())
        assert repo.get("main") == baseline()
        assert repo.get("missing") is None

    def test_put_again_replaces_and_count_stays_one(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.put(baseline(benchmark_id="b1"))
        repo.put(baseline(benchmark_id="b2", minutes=5))
        assert repo.count() == 1
        assert repo.get("main") == baseline(benchmark_id="b2", minutes=5)

    def test_list_is_newest_first_with_ties_by_name(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.put(baseline("a", minutes=0))
        repo.put(baseline("c", minutes=2))
        repo.put(baseline("b", minutes=2))
        assert [b.name for b in repo.list()] == ["b", "c", "a"]

    def test_delete_reports_whether_something_was_removed(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.put(baseline())
        assert repo.delete("main") is True
        assert repo.delete("main") is False
        assert repo.count() == 0
