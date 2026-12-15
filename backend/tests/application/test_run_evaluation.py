import threading

import pytest

from app.domain.exceptions import (
    InvalidEvaluationError,
    InvalidPromptError,
    ModelNotLoadedError,
    UnsupportedCapabilityError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.lifecycle import ModelState
from tests.application.evaluation_fixtures import CONFIG, OUTPUT, dataset, make
from tests.application.test_capability_enforcement import Flagged


def test_scores_each_item_in_order():
    runner, *_ = make()
    rec = runner.execute(dataset(OUTPUT, "other", "text"), "exact_match", CONFIG, None)
    assert [i.score for i in rec.items] == [1.0, 0.0, 0.0]
    assert [i.index for i in rec.items] == [0, 1, 2]
    assert rec.status == "completed"
    assert rec.evaluator_name == "exact_match" and rec.evaluator_version == "1"
    assert rec.protocol_version == "inferx-eval-1"
    assert rec.dataset.item_count == 3


def test_record_holds_hashes_not_text():
    import hashlib

    runner, *_ = make()
    rec = runner.execute(dataset(OUTPUT), "contains", CONFIG, None)
    item = rec.items[0]
    assert item.output_sha256 == hashlib.sha256(OUTPUT.encode()).hexdigest()
    assert item.output_tokens == 3 and item.ttft_ms is not None and item.total_ms is not None


def test_item_failure_is_recorded_and_run_continues():
    runner, *_ = make(fail_generate_after=1)
    rec = runner.execute(dataset(OUTPUT, OUTPUT, OUTPUT), "exact_match", CONFIG, None)
    assert [i.status for i in rec.items] == ["scored", "failed", "failed"]
    assert rec.items[1].failure_code == "inference_failed"
    assert rec.status == "completed" and rec.summary.n_failed == 2


def test_all_items_failed_has_no_mean():
    runner, *_ = make(fail_generate=True)
    rec = runner.execute(dataset("a", "b"), "exact_match", CONFIG, None)
    assert rec.status == "completed"
    assert rec.summary.score_mean is None and rec.summary.n_failed == 2


def test_cancel_before_second_item_stores_partial_cancelled_record():
    runner, _, _, _, repo = make()
    cancel = threading.Event()
    rec = runner.execute(
        dataset(OUTPUT, OUTPUT, OUTPUT),
        "exact_match",
        CONFIG,
        None,
        cancel,
        lambda done, total: cancel.set(),
    )
    assert rec.status == "cancelled" and len(rec.items) == 1
    assert rec.summary.complete is False and rec.summary.n_not_run == 2
    assert repo.get(rec.evaluation_id) == rec


def test_validate_runs_guard_first():
    fake = Flagged()
    runner, _, _, gate, repo = make(fake=fake)
    with pytest.raises(UnsupportedCapabilityError) as info:
        runner.execute(dataset("a"), "exact_match", CONFIG, None)
    assert info.value.names == ("token_timings",)
    assert "generate" not in fake.calls and repo.count() == 0 and gate.running == 0


def test_validate_rejects_unsupported_sampling_control():
    from tests.fakes.reduced_model_execution import ReducedModelExecution

    runner, fake, *_ = make(fake=ReducedModelExecution())
    cfg = GenerationConfig(max_new_tokens=3, temperature=0.5, top_k=5)
    with pytest.raises(UnsupportedCapabilityError):
        runner.validate(dataset("a"), "exact_match", cfg, None)
    assert "generate" not in fake.calls


def test_validate_rejects_every_over_long_prompt_before_any_generation():
    runner, fake, *_ = make()
    ds = dataset("a", "b")
    from app.domain.evaluation.dataset import Dataset, DatasetItem

    ds = Dataset(ds.provenance, (*ds.items, DatasetItem("x" * 1001, "r")))
    with pytest.raises(InvalidPromptError):
        runner.execute(ds, "exact_match", CONFIG, None)
    assert "generate" not in fake.calls


def test_validate_rejects_unknown_evaluator_and_oversized_max_new_tokens_and_label():
    runner, *_ = make()
    with pytest.raises(InvalidEvaluationError):
        runner.validate(dataset("a"), "regex", CONFIG, None)
    with pytest.raises(Exception, match="max_new_tokens exceeds"):
        runner.validate(dataset("a"), "exact_match", GenerationConfig(max_new_tokens=9), None)
    with pytest.raises(Exception, match="label"):
        runner.validate(dataset("a"), "exact_match", CONFIG, "=bad")


def test_model_not_loaded_propagates_and_stores_nothing():
    runner, _, _, _, repo = make(load=False)
    with pytest.raises(ModelNotLoadedError):
        runner.execute(dataset("a"), "exact_match", CONFIG, None)
    assert repo.count() == 0


def test_slot_and_busy_released_on_every_exit():
    runner, _, lifecycle, gate, _ = make(fail_generate=True)
    runner.execute(dataset("a"), "exact_match", CONFIG, None)
    cancel = threading.Event()
    cancel.set()
    runner.execute(dataset("a", "b"), "exact_match", CONFIG, None, cancel)
    assert gate.running == 0 and lifecycle.state is ModelState.READY


def test_progress_callback_reports_done_and_total():
    runner, *_ = make()
    seen = []
    runner.execute(
        dataset("a", "b"), "exact_match", CONFIG, None, None, lambda d, t: seen.append((d, t))
    )
    assert seen == [(1, 2), (2, 2)]


class _ForeignError(Exception):
    """Like urllib's HTTPError, third-party exceptions can carry a non-string ``code``."""

    code = 503


def test_a_foreign_exception_with_a_non_string_code_fails_the_item_not_the_run():
    from tests.fakes.fake_model_execution import FakeModelExecution

    class Raising(FakeModelExecution):
        def generate(self, prompt, config):
            raise _ForeignError("boom")

    runner, *_ = make(fake=Raising())
    rec = runner.execute(dataset("a", "b"), "exact_match", CONFIG, None)
    assert [i.status for i in rec.items] == ["failed", "failed"]
    assert {i.failure_code for i in rec.items} == {"internal_error"}
    assert rec.status == "completed"


def test_cancel_already_set_when_the_run_starts_stores_an_empty_cancelled_record():
    runner, _, _, _, repo = make()
    cancel = threading.Event()
    cancel.set()
    rec = runner.execute(dataset(OUTPUT, OUTPUT), "exact_match", CONFIG, None, cancel=cancel)
    assert rec.status == "cancelled" and len(rec.items) == 0
    assert rec.summary.complete is False and rec.summary.n_not_run == 2
    assert repo.get(rec.evaluation_id) is not None
