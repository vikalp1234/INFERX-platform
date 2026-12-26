import pytest


def test_a_precision_difference_has_its_own_fixed_warning():
    from app.application.use_cases.compare_benchmarks import comparison_warnings
    from tests.application.regression_fixtures import record

    a = record("a", environment={"precision": "float32", "resolved_dtype": "float32"})
    b = record("b", environment={"precision": "bfloat16", "resolved_dtype": "bfloat16"})
    assert "precision differs between the two benchmarks" in comparison_warnings(a, b)
    same = record("c", environment={"precision": "float32", "resolved_dtype": "float32"})
    assert "precision differs between the two benchmarks" not in comparison_warnings(a, same)


def test_two_records_without_a_precision_do_not_get_the_warning():
    from app.application.use_cases.compare_benchmarks import comparison_warnings
    from tests.application.regression_fixtures import record

    assert "precision differs between the two benchmarks" not in comparison_warnings(
        record("a"), record("b")
    )


@pytest.mark.parametrize("new,warns", [("checkpoint", False), ("float32", True)])
def test_a_record_without_a_precision_counts_as_the_checkpoint_dtype(new, warns):
    from app.application.use_cases.compare_benchmarks import comparison_warnings
    from tests.application.regression_fixtures import record

    old = record("a", environment={})
    fresh = record("b", environment={"precision": new, "resolved_dtype": "x"})
    text = "precision differs between the two benchmarks"
    assert (text in comparison_warnings(old, fresh)) is warns
    assert (text in comparison_warnings(fresh, old)) is warns
