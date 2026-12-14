import dataclasses
from datetime import UTC, datetime

import pytest

from app.domain.exceptions import InvalidExperimentError
from app.domain.experiments.experiment import (
    SWEEP_TARGET_TOKENS,
    Experiment,
    ExperimentRun,
    point_label,
    prompt_identity,
    validate_experiment_definition,
)
from app.domain.inference.generation import GenerationConfig

G = GenerationConfig(max_new_tokens=16)


def check(**over):
    args = {
        "name": "ctx sweep-1",
        "question": "How does TTFT change with prompt length?",
        "kind": "context_sweep",
        "warmup_runs": 1,
        "measured_runs": 5,
        "config": G,
        "has_prompt": False,
        "sweep_targets": [64, 16],
    }
    args.update(over)
    return validate_experiment_definition(**args)


def test_valid_sweep_returns_sorted_targets_and_valid_repeat_returns_none():
    assert check() == (16, 64)
    assert check(kind="repeat", has_prompt=True, sweep_targets=None) is None


@pytest.mark.parametrize("name", ["=cmd", "", " x", "a" * 65, "bad/name"])
def test_bad_names_rejected(name):
    with pytest.raises(InvalidExperimentError):
        check(name=name)


def test_name_of_64_chars_accepted():
    assert check(name="a" * 64) == (16, 64)


@pytest.mark.parametrize("question", ["", "q" * 501, "bad\x00char", "tab\there", "del\x7f"])
def test_bad_questions_rejected(question):
    with pytest.raises(InvalidExperimentError):
        check(question=question)


def test_question_bounds_and_newline_allowed():
    assert check(question="q") == (16, 64)
    assert check(question="q" * 500) == (16, 64)
    assert check(question="line one\nline two") == (16, 64)


def test_kind_must_match_prompt_and_targets():
    with pytest.raises(InvalidExperimentError):
        check(kind="repeat", has_prompt=False, sweep_targets=None)
    with pytest.raises(InvalidExperimentError):
        check(kind="repeat", has_prompt=True, sweep_targets=[16])
    with pytest.raises(InvalidExperimentError):
        check(has_prompt=True)
    with pytest.raises(InvalidExperimentError):
        check(kind="other")


@pytest.mark.parametrize(
    "targets", [[], [16, 16], [17], [1024], list(SWEEP_TARGET_TOKENS) + [16], [True]]
)
def test_bad_targets_rejected(targets):
    with pytest.raises(InvalidExperimentError):
        check(sweep_targets=targets)


def test_all_seven_targets_allowed():
    assert check(sweep_targets=list(reversed(SWEEP_TARGET_TOKENS))) == SWEEP_TARGET_TOKENS


def test_sweep_must_be_greedy():
    with pytest.raises(InvalidExperimentError):
        check(config=GenerationConfig(max_new_tokens=16, temperature=0.7))


def test_run_counts_reuse_benchmark_limits():
    with pytest.raises(Exception, match="measured_runs"):
        check(measured_runs=201)
    with pytest.raises(Exception, match="warmup_runs"):
        check(warmup_runs=6)


def test_prompt_identity_is_sha256_and_length():
    assert prompt_identity("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        3,
    )


def test_point_label():
    assert point_label("repeat", None) == "repeat"
    assert point_label("context_sweep", 256) == "context=256 tokens"


def test_dataclasses_are_frozen():
    e = Experiment(
        "e",
        "n",
        "q",
        "repeat",
        datetime(2026, 12, 14, tzinfo=UTC),
        1,
        3,
        {},
        "h",
        3,
        None,
        None,
        None,
    )
    r = ExperimentRun("r", "e", e.created_at, None, "running", None, 1, 0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.name = "x"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.points_done = 1  # type: ignore[misc]
