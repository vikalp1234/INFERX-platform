import pytest

from app.domain.evaluation.samples import SAMPLE_DATASET_ID, load_sample
from app.domain.exceptions import InvalidEvaluationError


def test_sample_has_twenty_items_and_stable_hash():
    a, b = load_sample(SAMPLE_DATASET_ID), load_sample(SAMPLE_DATASET_ID)
    assert SAMPLE_DATASET_ID == "sample-arithmetic-v1"
    assert len(a.items) == 20 and a.provenance.item_count == 20
    assert a.provenance.sha256 == b.provenance.sha256 and len(a.provenance.sha256) == 64


def test_sample_is_labelled_synthetic_with_a_licence():
    p = load_sample(SAMPLE_DATASET_ID).provenance
    assert "synthetic" in p.source and p.licence.strip() and p.name == SAMPLE_DATASET_ID


def test_sample_items_are_within_limits():
    for item in load_sample(SAMPLE_DATASET_ID).items:
        assert item.prompt.strip() and item.reference.strip() and len(item.prompt) <= 4000


def test_unknown_sample_raises():
    with pytest.raises(InvalidEvaluationError):
        load_sample("nope")


def test_sample_prompts_are_completion_style_for_models_without_a_chat_template():
    # INFERX sends prompts as raw text. An instruct model given a question such as "What is
    # 2 + 3?" answered with an empty string on the default model, so every item scored 0.0.
    # "2 + 3 =" gets a real completion.
    for item in load_sample(SAMPLE_DATASET_ID).items:
        assert item.prompt.endswith(" =") and "?" not in item.prompt
