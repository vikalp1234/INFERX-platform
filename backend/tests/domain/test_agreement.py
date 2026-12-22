from app.domain.benchmarks.agreement import compare_outputs
from app.domain.inference.generation import GenerationResult


def test_identical_outputs_agree_fully():
    a = compare_outputs([1, 2, 3], [1, 2, 3])
    assert (a.exact_match, a.common_prefix_tokens, a.position_agreement) == (True, 3, 1.0)
    assert (a.output_tokens, a.reference_tokens) == (3, 3)


def test_a_changed_token_ends_the_common_prefix():
    a = compare_outputs([1, 2, 3, 4], [1, 2, 9, 4])
    assert (a.exact_match, a.common_prefix_tokens, a.position_agreement) == (False, 2, 0.75)


def test_a_shorter_output_is_scored_over_the_longer_length():
    a = compare_outputs([1, 2, 3, 4], [1, 2])
    assert (a.exact_match, a.common_prefix_tokens, a.position_agreement) == (False, 2, 0.5)
    assert (a.output_tokens, a.reference_tokens) == (2, 4)


def test_two_empty_outputs_are_identical():
    a = compare_outputs([], [])
    assert (a.exact_match, a.position_agreement) == (True, 1.0)


def test_one_empty_output_agrees_nowhere():
    a = compare_outputs([1], [])
    assert (a.exact_match, a.common_prefix_tokens, a.position_agreement) == (False, 0, 0.0)


def test_token_ids_stay_out_of_the_repr():
    assert "(7, 8)" not in repr(GenerationResult("t", 1, 2, token_ids=(7, 8)))
