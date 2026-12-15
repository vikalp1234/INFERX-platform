"""Deterministic evaluators. Lexical only: none of them understands meaning.

All three normalise both sides first (Unicode NFKC, case-fold, collapse whitespace, strip) and
return a float in [0, 1]. An empty normalised reference never scores.
"""

import unicodedata
from collections import Counter
from collections.abc import Mapping
from types import MappingProxyType
from typing import Protocol

from app.domain.exceptions import InvalidEvaluationError

_NORMALISATION = (
    "Both texts are normalised first: Unicode NFKC, case-folded, whitespace collapsed to single "
    "spaces, stripped."
)


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


class Evaluator(Protocol):
    name: str
    version: str
    limitations: str

    def score(self, output: str, reference: str) -> float: ...


class _ExactMatch:
    name = "exact_match"
    version = "1"
    limitations = (
        "1.0 only if the output equals the reference after normalisation, else 0.0. Any extra "
        "words, punctuation or explanation scores 0.0, and a correct answer worded differently "
        f"also scores 0.0. {_NORMALISATION}"
    )

    def score(self, output: str, reference: str) -> float:
        expected = normalise(reference)
        return 1.0 if expected and normalise(output) == expected else 0.0


class _Contains:
    name = "contains"
    version = "1"
    limitations = (
        "1.0 if the normalised reference appears anywhere inside the normalised output, else "
        "0.0. A long output that mentions the reference among wrong claims still scores 1.0, and "
        f"a synonym scores 0.0. {_NORMALISATION}"
    )

    def score(self, output: str, reference: str) -> float:
        expected = normalise(reference)
        return 1.0 if expected and expected in normalise(output) else 0.0


class _TokenF1:
    name = "token_f1"
    version = "1"
    limitations = (
        "Word-level F1 between the output and the reference (multiset overlap of whitespace-"
        "separated tokens), from 0.0 to 1.0. It rewards shared words, not meaning or word order, "
        f"and 0.0 when either side is empty. {_NORMALISATION}"
    )

    def score(self, output: str, reference: str) -> float:
        out, ref = normalise(output).split(), normalise(reference).split()
        if not out or not ref:
            return 0.0
        overlap = sum((Counter(out) & Counter(ref)).values())
        if overlap == 0:
            return 0.0
        precision, recall = overlap / len(out), overlap / len(ref)
        return 2 * precision * recall / (precision + recall)


EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {e.name: e for e in (_ExactMatch(), _Contains(), _TokenF1())}
)


def get_evaluator(name: str) -> Evaluator:
    evaluator = EVALUATORS.get(name)
    if evaluator is None:
        raise InvalidEvaluationError(f"unknown evaluator; available: {', '.join(EVALUATORS)}")
    return evaluator
