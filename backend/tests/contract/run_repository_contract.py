"""Behavior every RunRepository implementation must satisfy."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.exceptions import DuplicateRunError
from app.domain.inference.run_record import InferenceRunRecord

T0 = datetime(2026, 11, 28, 12, 0, 0, 123456, tzinfo=UTC)


def make_record(request_id="req-1", offset_s=0, status="completed", **overrides):
    fields = {
        "request_id": request_id,
        "created_at": T0 + timedelta(seconds=offset_s),
        "kind": "generate",
        "model_id": "HuggingFaceTB/SmolLM2-360M-Instruct",
        "revision": "a10cc1512eabd3dde888204e902eca88bddb4951",
        "status": status,
        "finish_reason": "length",
        "error_code": None,
        "prompt_tokens": 5,
        "output_tokens": 3,
        "config": {"max_new_tokens": 3, "temperature": 0.8, "top_k": None, "seed": 7},
        "token_offsets_ns": (100, 200, 300),
        "ttft_ms": 0.0001,
        "tpot_ms": 0.0001,
        "decode_tps": 10000000.0,
        "total_ms": 0.0004,
        "environment": {"python": "3.12.16", "device": "cpu"},
    }
    fields.update(overrides)
    return InferenceRunRecord(**fields)


class RunRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    @pytest.fixture
    def repo(self, tmp_path):
        return self.make_repo(tmp_path)

    def test_roundtrip_preserves_every_field(self, repo):
        record = make_record()
        repo.add(record)
        assert repo.get("req-1") == record

    def test_roundtrip_with_none_metrics_and_empty_offsets(self, repo):
        record = make_record(
            "req-n",
            status="failed",
            finish_reason=None,
            error_code="inference_failed",
            prompt_tokens=None,
            output_tokens=None,
            token_offsets_ns=(),
            ttft_ms=None,
            tpot_ms=None,
            decode_tps=None,
            total_ms=None,
        )
        repo.add(record)
        assert repo.get("req-n") == record

    def test_created_at_is_timezone_aware_utc(self, repo):
        repo.add(make_record())
        assert repo.get("req-1").created_at.tzinfo is not None
        assert repo.get("req-1").created_at.utcoffset() == timedelta(0)

    def test_duplicate_add_raises(self, repo):
        repo.add(make_record())
        with pytest.raises(DuplicateRunError):
            repo.add(make_record())

    def test_get_unknown_is_none(self, repo):
        assert repo.get("nope") is None

    def test_list_is_newest_first_with_limit_and_offset(self, repo):
        for i in range(5):
            repo.add(make_record(f"r{i}", offset_s=i))
        assert [r.request_id for r in repo.list(limit=3, offset=0, status=None)] == [
            "r4",
            "r3",
            "r2",
        ]
        assert [r.request_id for r in repo.list(limit=3, offset=3, status=None)] == ["r1", "r0"]

    def test_list_ties_break_by_request_id(self, repo):
        for rid in ("b", "a", "c"):
            repo.add(make_record(rid, offset_s=0))
        assert [r.request_id for r in repo.list(10, 0, None)] == ["a", "b", "c"]

    def test_status_filter_and_count(self, repo):
        repo.add(make_record("ok1", 1))
        repo.add(make_record("ok2", 2))
        repo.add(make_record("bad", 3, status="failed", error_code="inference_failed"))
        assert [r.request_id for r in repo.list(10, 0, "failed")] == ["bad"]
        assert repo.count(None) == 3
        assert repo.count("completed") == 2
        assert repo.count("cancelled") == 0

    def test_delete_true_once_then_false(self, repo):
        repo.add(make_record())
        assert repo.delete("req-1") is True
        assert repo.delete("req-1") is False
        assert repo.get("req-1") is None
