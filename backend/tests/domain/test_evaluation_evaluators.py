import pytest

from app.domain.evaluation.evaluators import EVALUATORS, get_evaluator, normalise
from app.domain.exceptions import InvalidEvaluationError


def test_normalise_nfkc_casefold_and_whitespace():
    assert normalise("  Hello \t\n World ") == "hello world"
    assert normalise("５") == "5"


@pytest.mark.parametrize(
    ("output", "reference", "expected"),
    [
        ("Fake  Output", "fake output", 1.0),
        ("fake output", "other", 0.0),
        ("", "x", 0.0),
        ("５", "5", 1.0),
    ],
)
def test_exact_match(output, reference, expected):
    assert get_evaluator("exact_match").score(output, reference) == expected


@pytest.mark.parametrize(
    ("output", "reference", "expected"),
    [
        ("the answer is 42 today", "42", 1.0),
        ("the answer is 41", "42", 0.0),
        ("", "42", 0.0),
    ],
)
def test_contains(output, reference, expected):
    assert get_evaluator("contains").score(output, reference) == expected


@pytest.mark.parametrize(
    ("output", "reference", "expected"),
    [
        ("the cat sat", "the cat", 0.8),
        ("the cat", "the cat", 1.0),
        ("a b", "c d", 0.0),
        ("", "a", 0.0),
        ("a", "", 0.0),
        ("a a b", "a b", 0.8),
    ],
)
def test_token_f1(output, reference, expected):
    assert get_evaluator("token_f1").score(output, reference) == pytest.approx(expected)


def test_every_evaluator_has_version_and_limitations():
    assert set(EVALUATORS) == {"exact_match", "contains", "token_f1"}
    for name, ev in EVALUATORS.items():
        assert ev.name == name
        assert ev.version == "1"
        assert ev.limitations.strip()


def test_get_evaluator_unknown_name_raises():
    with pytest.raises(InvalidEvaluationError):
        get_evaluator("regex")
