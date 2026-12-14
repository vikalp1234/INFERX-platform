"""Experiment definitions and runs. Pure domain code; no prompt text is ever held here.

A ``repeat`` experiment keeps the SHA-256 and length of its prompt; a ``context_sweep``
keeps a recipe (filler sentence and target token counts) from which prompts are rebuilt.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.domain.benchmarks.benchmark import validate_counts
from app.domain.exceptions import InvalidExperimentError
from app.domain.inference.generation import GenerationConfig

ExperimentKind = Literal["repeat", "context_sweep"]
RunStatus = Literal["running", "completed", "failed", "cancelled"]

SWEEP_TARGET_TOKENS: tuple[int, ...] = (16, 32, 64, 128, 256, 512, 768)
SWEEP_FILLER = (
    "The quick brown fox jumps over the lazy dog while the sun sets behind the quiet hills."
)
SWEEP_FILLER_VERSION = "sweep-filler-1"

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
MAX_QUESTION_CHARS = 500


@dataclass(frozen=True)
class Experiment:
    experiment_id: str
    name: str
    question: str
    kind: ExperimentKind
    created_at: datetime  # timezone-aware UTC
    warmup_runs: int
    measured_runs: int
    config: Mapping[str, object]
    prompt_sha256: str | None  # repeat only
    prompt_chars: int | None  # repeat only
    sweep_targets: tuple[int, ...] | None  # sweep only, ascending
    sweep_filler: str | None  # sweep only
    sweep_filler_version: str | None  # sweep only


@dataclass(frozen=True)
class ExperimentRun:
    run_id: str
    experiment_id: str
    created_at: datetime
    finished_at: datetime | None
    status: RunStatus
    error_code: str | None
    points_planned: int
    points_done: int


def validate_experiment_definition(
    name: str,
    question: str,
    kind: str,
    warmup_runs: int,
    measured_runs: int,
    config: GenerationConfig,
    has_prompt: bool,
    sweep_targets: Sequence[int] | None,
) -> tuple[int, ...] | None:
    """Raise ``InvalidExperimentError`` for a bad definition; return the sorted sweep targets
    (``None`` for a repeat experiment)."""
    if _NAME.fullmatch(name) is None:
        raise InvalidExperimentError("name must match [A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
    if not 1 <= len(question) <= MAX_QUESTION_CHARS or any(
        (ord(c) < 32 and c != "\n") or ord(c) == 127 for c in question
    ):
        raise InvalidExperimentError(
            f"question must be 1..{MAX_QUESTION_CHARS} characters without control characters"
        )
    validate_counts(warmup_runs, measured_runs)
    if kind == "repeat":
        if not has_prompt:
            raise InvalidExperimentError("a repeat experiment needs a prompt")
        if sweep_targets is not None:
            raise InvalidExperimentError("sweep_targets apply only to a context_sweep")
        return None
    if kind != "context_sweep":
        raise InvalidExperimentError("kind must be repeat or context_sweep")
    if has_prompt:
        raise InvalidExperimentError("a context_sweep does not take a prompt")
    if not config.is_greedy:
        raise InvalidExperimentError("a context_sweep must be greedy (temperature 0)")
    targets = list(sweep_targets or [])
    if (
        not 1 <= len(targets) <= len(SWEEP_TARGET_TOKENS)
        or len(set(targets)) != len(targets)
        or any(isinstance(t, bool) or t not in SWEEP_TARGET_TOKENS for t in targets)
    ):
        raise InvalidExperimentError(
            f"sweep_targets must be distinct values from {list(SWEEP_TARGET_TOKENS)}"
        )
    return tuple(sorted(targets))


def prompt_identity(prompt: str) -> tuple[str, int]:
    return hashlib.sha256(prompt.encode()).hexdigest(), len(prompt)


def point_label(kind: ExperimentKind, target: int | None) -> str:
    return "repeat" if kind == "repeat" else f"context={target} tokens"
