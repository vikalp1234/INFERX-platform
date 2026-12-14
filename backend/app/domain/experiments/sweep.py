"""Deterministic synthetic prompts for the context-length sweep.

The prompt is the filler sentence's words, cycled, joined by single spaces. For a target of T
tokens the longest word count whose text tokenizes to at most T tokens is used, so the same
tokenizer always rebuilds the same prompt and no text needs to be stored.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.exceptions import InvalidExperimentError
from app.domain.experiments.experiment import SWEEP_FILLER


@dataclass(frozen=True)
class SweepPrompt:
    text: str
    target_tokens: int
    observed_tokens: int  # may be below the target; always recorded


def build_sweep_prompt(
    target_tokens: int, count_tokens: Callable[[str], int], filler: str = SWEEP_FILLER
) -> SweepPrompt:
    words = filler.split()

    def text_of(k: int) -> str:
        return " ".join(words[i % len(words)] for i in range(k))

    if count_tokens(text_of(1)) > target_tokens:
        raise InvalidExperimentError("a single filler word already exceeds the target length")
    # each word is at least one token, so k never needs to exceed the target
    low, high = 1, target_tokens
    while low < high:
        mid = (low + high + 1) // 2
        if count_tokens(text_of(mid)) <= target_tokens:
            low = mid
        else:
            high = mid - 1
    text = text_of(low)
    return SweepPrompt(text, target_tokens, count_tokens(text))
