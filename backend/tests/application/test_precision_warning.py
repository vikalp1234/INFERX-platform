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
