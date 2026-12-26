import pytest

from app.domain.exceptions import InvalidBenchmarkConfigError
from app.domain.inference.precision import (
    MAX_MATRIX_PRECISIONS,
    PRECISIONS,
    REFERENCE_PRECISION,
    LoadedPrecision,
    validate_matrix_precisions,
    validate_precision,
)


def test_the_five_precisions_are_fixed():
    assert PRECISIONS == ("checkpoint", "float32", "bfloat16", "float16", "int8_dynamic")
    assert REFERENCE_PRECISION == "float32" and MAX_MATRIX_PRECISIONS == 4


@pytest.mark.parametrize("name", PRECISIONS)
def test_each_known_precision_is_accepted(name):
    assert validate_precision(name) == name


@pytest.mark.parametrize("name", ["fp8", "", "FLOAT32", "int4", " float32"])
def test_an_unknown_precision_is_refused(name):
    with pytest.raises(InvalidBenchmarkConfigError):
        validate_precision(name)


def test_matrix_precisions_keep_their_order():
    assert validate_matrix_precisions(["bfloat16", "int8_dynamic"]) == ("bfloat16", "int8_dynamic")


@pytest.mark.parametrize(
    "values",
    [
        [],
        ["checkpoint", "bfloat16", "float16", "int8_dynamic", "checkpoint"],
        ["bfloat16", "bfloat16"],
        ["float32"],
        ["bfloat16", "fp8"],
    ],
)
def test_a_bad_matrix_list_is_refused(values):
    with pytest.raises(InvalidBenchmarkConfigError):
        validate_matrix_precisions(values)


def test_five_distinct_others_are_too_many():
    with pytest.raises(InvalidBenchmarkConfigError):
        validate_matrix_precisions(["checkpoint", "bfloat16", "float16", "int8_dynamic", "x"])


def test_loaded_precision_holds_both_names():
    assert LoadedPrecision("checkpoint", "bfloat16").resolved == "bfloat16"
