from dataclasses import dataclass

from app.domain.inference.run_record import InferenceRunRecord


@dataclass(frozen=True)
class RunPage:
    items: list[InferenceRunRecord]
    total: int
