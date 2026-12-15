from dataclasses import dataclass


@dataclass(frozen=True)
class EvaluationLimits:
    """Bounds on an uploaded evaluation dataset."""

    max_items: int
    max_dataset_bytes: int
    max_item_chars: int
