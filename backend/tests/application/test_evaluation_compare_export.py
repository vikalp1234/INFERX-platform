import json
from datetime import UTC, datetime

import pytest

from app.application.use_cases.compare_evaluations import CompareEvaluations
from app.application.use_cases.evaluation_history import EvaluationHistory
from app.application.use_cases.export_evaluation import ExportEvaluation
from app.domain.evaluation.dataset import DatasetProvenance
from app.domain.evaluation.record import (
    PROTOCOL_LIMITATIONS,
    PROTOCOL_VERSION,
    EvaluationRecord,
    ItemResult,
)
from app.domain.exceptions import EvaluationNotFoundError, NotComparableError
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository


def item(i, score, ttft=10.0):
    return ItemResult(i, "scored", score, None, 3, 3, ttft, ttft * 2, "a" * 64)


def failed(i):
    return ItemResult(i, "failed", None, "inference_failed", None, None, None, None, None)


def rec(eid, *, items=None, sha="s" * 64, evaluator="exact_match", version="1", status="completed",
        model="m", config=None, env=None, label=None):  # fmt: skip
    items = items if items is not None else (item(0, 1.0), item(1, 0.0))
    return EvaluationRecord(
        evaluation_id=eid,
        created_at=datetime(2026, 12, 15, tzinfo=UTC),
        label=label,
        status=status,
        error_code=None,
        model_id=model,
        revision="r",
        evaluator_name=evaluator,
        evaluator_version=version,
        dataset=DatasetProvenance("ds", "src", "lic", sha, 2),
        config=config or {"max_new_tokens": 3},
        items=tuple(items),
        environment=env or {"engine": "fake"},
        limitations=PROTOCOL_LIMITATIONS,
        protocol_version=PROTOCOL_VERSION,
    )


def repo_with(*records):
    repo = InMemoryEvaluationRepository()
    for r in records:
        repo.add(r)
    return repo


def test_compare_reports_means_and_deltas():
    a = rec("a", items=(item(0, 0.0, 10.0), item(1, 1.0, 10.0)))
    b = rec("b", items=(item(0, 1.0, 5.0), item(1, 1.0, 5.0)))
    cmp = CompareEvaluations(repo_with(a, b)).execute("a", "b")
    by = {m.metric: m for m in cmp.metrics}
    assert set(by) == {"score", "pass_rate", "ttft_ms", "total_ms"}
    assert by["score"].mean_a == 0.5 and by["score"].mean_b == 1.0 and by["score"].delta == 0.5
    assert by["ttft_ms"].delta == -5.0 and by["ttft_ms"].delta_percent == -50.0
    assert by["score"].n_a == 2 and by["score"].n_b == 2
    assert cmp.warnings == ()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sha": "z" * 64}, "datasets differ"),
        ({"evaluator": "contains"}, "evaluators differ"),
        ({"version": "2"}, "evaluator versions differ"),
        ({"status": "cancelled"}, "an evaluation is incomplete"),
        ({"status": "failed"}, "an evaluation is incomplete"),
    ],
)
def test_compare_refuses_with_fixed_message(kwargs, message):
    repo = repo_with(rec("a"), rec("b", **kwargs))
    with pytest.raises(NotComparableError) as info:
        CompareEvaluations(repo).execute("a", "b")
    assert str(info.value) == message


def test_compare_warns_on_differing_model_config_environment_engine_and_failures():
    b = rec("b", model="m2", config={"max_new_tokens": 4}, env={"engine": "other", "x": "1"},
            items=(item(0, 1.0), failed(1)))  # fmt: skip
    warnings = CompareEvaluations(repo_with(rec("a"), b)).execute("a", "b").warnings
    assert "model differs between the two evaluations" in warnings
    assert "generation config differs" in warnings
    assert "environment differs" in warnings
    assert "engine differs between the two evaluations" in warnings
    assert "1 items failed in B" in warnings


def test_compare_missing_id_raises_not_found():
    with pytest.raises(EvaluationNotFoundError):
        CompareEvaluations(repo_with(rec("a"))).execute("a", "nope")


def test_history_list_get_and_missing():
    h = EvaluationHistory(repo_with(rec("a"), rec("b")))
    items, total = h.list(1, 0)
    assert len(items) == 1 and total == 2
    assert h.get("a").evaluation_id == "a"
    with pytest.raises(EvaluationNotFoundError):
        h.get("nope")


def test_export_json_has_manifest_and_no_text_keys():
    out = ExportEvaluation(repo_with(rec("a", label="lab"))).execute("a", "json")
    assert out.filename == "evaluation-a.json" and out.content_type == "application/json"
    doc = json.loads(out.content)
    m = doc["manifest"]
    assert m["protocol_version"] == "inferx-eval-1"
    assert m["evaluator"] == {"name": "exact_match", "version": "1"}
    assert m["dataset"]["sha256"] == "s" * 64 and m["model_id"] == "m"
    assert m["environment"]["engine"] == "fake" and "reproduce" in m
    assert doc["summary"]["score_mean"] == 0.5 and len(doc["items"]) == 2

    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    assert not {"prompt", "reference", "text"} & set(keys(doc))


def test_export_markdown_has_limitations_failure_count_and_table():
    out = ExportEvaluation(repo_with(rec("a", items=(item(0, 1.0), failed(1))))).execute("a", "md")
    assert out.filename == "evaluation-a.md" and out.content_type == "text/markdown"
    assert PROTOCOL_LIMITATIONS[0] in out.content
    assert "failed: 1" in out.content and "inferx-eval-1" in out.content
    assert "| 0 |" in out.content and "inference_failed" in out.content


def test_export_missing_id_raises():
    with pytest.raises(EvaluationNotFoundError):
        ExportEvaluation(repo_with()).execute("nope", "json")
