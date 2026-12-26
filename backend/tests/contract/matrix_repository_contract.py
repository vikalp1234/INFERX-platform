from datetime import UTC, datetime, timedelta

from app.application.dto.matrix import MatrixRecord, VariantResult
from app.domain.benchmarks.agreement import OutputAgreement

T0 = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def matrix(matrix_id="m1", status="queued", minutes=0):
    variants = (
        VariantResult("float32", "completed", "float32", "b1", None, None, True),
        VariantResult(
            "int8_dynamic",
            "completed",
            "int8 dynamic (Linear layers), qnnpack",
            "b2",
            None,
            OutputAgreement(False, 4, 16, 16, 0.5),
            True,
        ),
        VariantResult("float16", "failed", None, None, "model_load_failed", None, None),
    )
    return MatrixRecord(
        matrix_id=matrix_id,
        status=status,
        created_at=T0 + timedelta(minutes=minutes),
        finished_at=None,
        error_code=None,
        prompt_sha256="a" * 64,
        prompt_chars=11,
        config={"max_new_tokens": 8, "warmup_runs": 1, "measured_runs": 5, "label": None},
        variants=variants,
    )


class MatrixRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    def test_save_then_get_round_trips_every_field(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.save(matrix())
        assert repo.get("m1") == matrix()

    def test_get_unknown_returns_none(self, tmp_path):
        assert self.make_repo(tmp_path).get("nope") is None

    def test_saving_again_replaces(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.save(matrix())
        repo.save(matrix(status="completed"))
        assert repo.get("m1").status == "completed" and repo.count() == 1

    def test_list_is_newest_first_and_bounded(self, tmp_path):
        repo = self.make_repo(tmp_path)
        for i in range(4):
            repo.save(matrix(f"m{i}", minutes=i))
        assert [m.matrix_id for m in repo.list(3)] == ["m3", "m2", "m1"]

    def test_mark_interrupted_fails_active_matrices_only(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.save(matrix("q", "queued"))
        repo.save(matrix("r", "running"))
        repo.save(matrix("c", "completed"))
        assert repo.mark_interrupted(T0 + timedelta(hours=1)) == 2
        assert repo.get("q").status == "failed" and repo.get("q").error_code == "interrupted"
        assert repo.get("r").finished_at == T0 + timedelta(hours=1)
        assert repo.get("c").status == "completed"

    def test_delete_removes_one_and_says_whether_it_existed(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.save(matrix())
        repo.save(matrix("m2"))
        assert repo.delete("m1") is True
        assert repo.delete("m1") is False
        assert repo.get("m1") is None and repo.count() == 1
