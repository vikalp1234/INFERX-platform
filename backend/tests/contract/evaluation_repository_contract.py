"""Behavior every EvaluationRepository implementation must satisfy."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.evaluation.dataset import DatasetProvenance
from app.domain.evaluation.record import (
    PROTOCOL_LIMITATIONS,
    PROTOCOL_VERSION,
    EvaluationRecord,
    ItemResult,
)
from app.domain.exceptions import DuplicateRunError

T0 = datetime(2026, 12, 15, 12, 0, 0, 123456, tzinfo=UTC)


def make_evaluation(evaluation_id="e1", offset_s=0, **overrides):
    fields = {
        "evaluation_id": evaluation_id,
        "created_at": T0 + timedelta(seconds=offset_s),
        "label": "smoke-1",
        "status": "completed",
        "error_code": None,
        "model_id": "HuggingFaceTB/SmolLM2-360M-Instruct",
        "revision": "a10cc1512eabd3dde888204e902eca88bddb4951",
        "evaluator_name": "token_f1",
        "evaluator_version": "1",
        "dataset": DatasetProvenance("ds", "unit test", "test-only", "e" * 64, 3),
        "config": {"max_new_tokens": 3, "temperature": 0.0, "top_k": None, "seed": None},
        "items": (
            ItemResult(0, "scored", 0.5, None, 5, 3, 10.5, 40.0, "a" * 64),
            ItemResult(1, "scored", 1.0, None, 5, 1, 11.0, 12.0, "b" * 64),
            ItemResult(2, "failed", None, "inference_failed", None, None, None, None, None),
        ),
        "environment": {"python": "3.12.16", "device": "cpu", "engine": "fake"},
        "limitations": PROTOCOL_LIMITATIONS,
        "protocol_version": PROTOCOL_VERSION,
    }
    fields.update(overrides)
    return EvaluationRecord(**fields)


class EvaluationRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    @pytest.fixture
    def repo(self, tmp_path):
        return self.make_repo(tmp_path)

    def test_round_trips_a_full_record(self, repo):
        record = make_evaluation()
        repo.add(record)
        assert repo.get("e1") == record

    def test_round_trips_a_partial_cancelled_record_with_no_label(self, repo):
        record = make_evaluation("e2", status="cancelled", label=None, items=())
        repo.add(record)
        assert repo.get("e2") == record

    def test_get_missing_is_none(self, repo):
        assert repo.get("nope") is None

    def test_duplicate_id_raises(self, repo):
        repo.add(make_evaluation())
        with pytest.raises(DuplicateRunError):
            repo.add(make_evaluation())

    def test_list_is_newest_first_with_paging_and_count(self, repo):
        for i, offset in enumerate((0, 20, 10)):
            repo.add(make_evaluation(f"e{i}", offset_s=offset))
        assert [r.evaluation_id for r in repo.list(10, 0)] == ["e1", "e2", "e0"]
        assert [r.evaluation_id for r in repo.list(1, 1)] == ["e2"]
        assert repo.count() == 3

    def test_created_at_comes_back_timezone_aware(self, repo):
        repo.add(make_evaluation())
        assert repo.get("e1").created_at == T0 and repo.get("e1").created_at.tzinfo is not None
