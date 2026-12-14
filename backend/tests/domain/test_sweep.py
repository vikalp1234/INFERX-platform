import math

import pytest

from app.domain.exceptions import InvalidExperimentError
from app.domain.experiments.experiment import SWEEP_FILLER
from app.domain.experiments.sweep import build_sweep_prompt


def per_word(n):
    return lambda text: n * len(text.split())


def test_one_token_per_word_hits_the_target_exactly():
    p = build_sweep_prompt(16, per_word(1))
    assert len(p.text.split()) == 16 and p.observed_tokens == 16 and p.target_tokens == 16


def test_two_tokens_per_word_halves_the_words():
    p = build_sweep_prompt(16, per_word(2))
    assert len(p.text.split()) == 8 and p.observed_tokens == 16


def test_observed_may_be_below_target_and_is_recorded():
    p = build_sweep_prompt(16, per_word(3))
    assert len(p.text.split()) == 5 and p.observed_tokens == 15 and p.target_tokens == 16


def test_one_word_too_long_raises():
    with pytest.raises(InvalidExperimentError):
        build_sweep_prompt(16, lambda t: 99)


def test_deterministic_and_only_filler_words_cycled_past_the_filler_length():
    a, b = build_sweep_prompt(40, per_word(1)), build_sweep_prompt(40, per_word(1))
    assert a == b
    words = SWEEP_FILLER.split()
    assert len(words) < 40
    assert a.text.split() == [words[i % len(words)] for i in range(40)]


def test_binary_search_makes_few_tokenizer_calls():
    calls = []

    def count(text):
        calls.append(text)
        return len(text.split())

    build_sweep_prompt(768, count)
    assert len(calls) <= math.ceil(math.log2(768)) + 2


def test_text_uses_single_spaces():
    assert "  " not in build_sweep_prompt(32, per_word(1)).text
