"""Numeric precisions a model can be loaded in, and the rules for a precision matrix.

``checkpoint`` is the dtype stored in the checkpoint (what INFERX loaded before precision was
selectable); the others are explicit. The reference of a matrix is always ``float32``.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.exceptions import InvalidBenchmarkConfigError

PRECISIONS: tuple[str, ...] = ("checkpoint", "float32", "bfloat16", "float16", "int8_dynamic")
REFERENCE_PRECISION = "float32"
MAX_MATRIX_PRECISIONS = 4


@dataclass(frozen=True)
class LoadedPrecision:
    requested: str  # the name that was asked for
    resolved: str  # what the weights actually are, for example "bfloat16"


def validate_precision(value: str) -> str:
    if value not in PRECISIONS:
        raise InvalidBenchmarkConfigError("precision is not supported")
    return value


def validate_matrix_precisions(values: Sequence[str]) -> tuple[str, ...]:
    """The precisions to run besides the reference: 1 to 4, known, distinct, in order."""
    if not 1 <= len(values) <= MAX_MATRIX_PRECISIONS:
        raise InvalidBenchmarkConfigError(
            f"choose 1 to {MAX_MATRIX_PRECISIONS} precisions besides {REFERENCE_PRECISION}"
        )
    checked = tuple(validate_precision(v) for v in values)
    if len(set(checked)) != len(checked):
        raise InvalidBenchmarkConfigError("precisions must not repeat")
    if REFERENCE_PRECISION in checked:
        raise InvalidBenchmarkConfigError(f"{REFERENCE_PRECISION} is always run as the reference")
    return checked
