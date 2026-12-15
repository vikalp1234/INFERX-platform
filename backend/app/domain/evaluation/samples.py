"""Bundled synthetic sample dataset(s): written for this project, no third-party content.

Prompts are completion-style ("7 + 8 =") because INFERX sends raw text with no chat template: an
instruct model asked a question in prose answered with an empty string on the default model.
"""

import json

from app.domain.evaluation.dataset import Dataset, parse_jsonl
from app.domain.exceptions import InvalidEvaluationError

SAMPLE_DATASET_ID = "sample-arithmetic-v1"
SAMPLE_SOURCE = "bundled synthetic sample"
SAMPLE_LICENCE = "project-authored; same licence as this repository"

_ARITHMETIC = (
    (2, "+", 3, 5), (7, "+", 8, 15), (12, "+", 9, 21), (40, "+", 25, 65), (6, "+", 6, 12),
    (9, "-", 4, 5), (20, "-", 7, 13), (15, "-", 15, 0), (50, "-", 18, 32), (31, "-", 9, 22),
    (3, "*", 4, 12), (5, "*", 5, 25), (7, "*", 6, 42), (9, "*", 8, 72), (11, "*", 2, 22),
    (12, "/", 4, 3), (20, "/", 5, 4), (36, "/", 6, 6), (81, "/", 9, 9), (100, "/", 10, 10),
)  # fmt: skip


def _jsonl() -> str:
    lines = (
        json.dumps({"prompt": f"{a} {op} {b} =", "reference": str(r)})
        for a, op, b, r in _ARITHMETIC
    )
    return "\n".join(lines) + "\n"


def sample_ids() -> tuple[str, ...]:
    return (SAMPLE_DATASET_ID,)


def load_sample(sample_id: str) -> Dataset:
    if sample_id != SAMPLE_DATASET_ID:
        raise InvalidEvaluationError(f"unknown sample dataset; available: {SAMPLE_DATASET_ID}")
    return parse_jsonl(
        _jsonl(),
        name=SAMPLE_DATASET_ID,
        source=SAMPLE_SOURCE,
        licence=SAMPLE_LICENCE,
        max_items=100,
        max_bytes=1_048_576,
        max_chars=4000,
    )
