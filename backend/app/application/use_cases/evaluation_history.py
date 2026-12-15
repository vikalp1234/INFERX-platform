from app.application.ports.outbound.evaluation_repository import EvaluationRepository
from app.domain.evaluation.record import EvaluationRecord
from app.domain.exceptions import EvaluationNotFoundError


class EvaluationHistory:
    def __init__(self, repository: EvaluationRepository) -> None:
        self._repository = repository

    def list(self, limit: int, offset: int) -> tuple[list[EvaluationRecord], int]:
        return self._repository.list(limit, offset), self._repository.count()

    def get(self, evaluation_id: str) -> EvaluationRecord:
        record = self._repository.get(evaluation_id)
        if record is None:
            raise EvaluationNotFoundError("evaluation not found")
        return record
