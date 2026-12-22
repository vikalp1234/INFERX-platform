"""How far one generated token sequence agrees with a reference one.

Computed from token ids during a run and then discarded; only these numbers are kept. Agreement
with a reference on one prompt is not accuracy.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class OutputAgreement:
    exact_match: bool
    common_prefix_tokens: int
    output_tokens: int
    reference_tokens: int
    position_agreement: float  # equal positions divided by the longer length


def compare_outputs(reference: Sequence[int], candidate: Sequence[int]) -> OutputAgreement:
    longer = max(len(reference), len(candidate))
    prefix = 0
    for ref, cand in zip(reference, candidate, strict=False):
        if ref != cand:
            break
        prefix += 1
    equal = sum(1 for ref, cand in zip(reference, candidate, strict=False) if ref == cand)
    return OutputAgreement(
        exact_match=list(reference) == list(candidate),
        common_prefix_tokens=prefix,
        output_tokens=len(candidate),
        reference_tokens=len(reference),
        position_agreement=1.0 if longer == 0 else equal / longer,
    )
