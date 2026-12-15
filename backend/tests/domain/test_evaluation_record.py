from datetime import UTC, datetime

import pytest

from app.domain.evaluation.dataset import DatasetProvenance
from app.domain.evaluation.record import PROTOCOL_VERSION, EvaluationRecord, ItemResult


def scored(i: int, score: float, ttft: float = 10.0) -> ItemResult:
    return ItemResult(i, "scored", score, None, 3, 3, ttft, ttft * 2, "a" * 64)


def failed(i: int) -> ItemResult:
    return ItemResult(i, "failed", None, "inference_failed", None, None, None, None, None)


def record(items, count=None, status="completed") -> EvaluationRecord:
    return EvaluationRecord(
        evaluation_id="e1",
        created_at=datetime(2026, 12, 15, tzinfo=UTC),
        label=None,
        status=status,
        error_code=None,
        model_id="m",
        revision="r",
        evaluator_name="exact_match",
        evaluator_version="1",
        dataset=DatasetProvenance("n", "s", "l", "b" * 64, count or len(items)),
        config={},
        items=tuple(items),
        environment={},
        limitations=("x",),
        protocol_version=PROTOCOL_VERSION,
    )


def test_protocol_version():
    assert PROTOCOL_VERSION == "inferx-eval-1"


@pytest.mark.parametrize(
    "args",
    [
        (0, "scored", None, None, 1, 1, 1.0, 1.0, "a"),
        (0, "scored", 1.5, None, 1, 1, 1.0, 1.0, "a"),
        (0, "scored", 0.5, "x", 1, 1, 1.0, 1.0, "a"),
        (0, "failed", 0.5, "x", None, None, None, None, None),
        (0, "failed", None, None, None, None, None, None, None),
    ],
)
def test_item_invariants(args):
    with pytest.raises(ValueError):
        ItemResult(*args)


def test_summary_ignores_failed_items_in_mean():
    s = record([scored(0, 1.0), scored(1, 0.0), failed(2)]).summary
    assert s.score_mean == 0.5
    assert s.pass_rate == 0.5
    assert (s.n_items, s.n_scored, s.n_failed, s.n_not_run) == (3, 2, 1, 0)
    assert s.complete is True


def test_summary_all_failed_has_no_mean():
    s = record([failed(0), failed(1)]).summary
    assert s.score_mean is None
    assert s.pass_rate is None
    assert s.n_failed == 2


def test_summary_counts_not_run_for_partial_record():
    s = record([scored(0, 1.0), scored(1, 1.0)], count=5, status="cancelled").summary
    assert s.n_not_run == 3
    assert s.complete is False


def test_percentiles_report_sample_count():
    s = record([scored(i, 1.0, ttft=float(i + 1)) for i in range(6)]).summary
    assert s.ttft_ms["p50"].n == 6
    assert s.ttft_ms["p50"].value is not None
    assert s.ttft_ms["p95"].value is None  # fewer than 20 samples
    assert s.total_ms["p50"].n == 6
