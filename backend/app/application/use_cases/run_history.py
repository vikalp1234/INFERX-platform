from app.application.dto.run_page import RunPage
from app.application.ports.outbound.run_repository import RunRepository
from app.domain.exceptions import RunNotFoundError
from app.domain.inference.run_record import InferenceRunRecord


class RunHistory:
    def __init__(self, repository: RunRepository) -> None:
        self._repository = repository

    def list(self, limit: int, offset: int, status: str | None) -> RunPage:
        return RunPage(
            items=self._repository.list(limit, offset, status),
            total=self._repository.count(status),
        )

    def get(self, request_id: str) -> InferenceRunRecord:
        record = self._repository.get(request_id)
        if record is None:
            raise RunNotFoundError("run not found")
        return record

    def delete(self, request_id: str) -> None:
        if not self._repository.delete(request_id):
            raise RunNotFoundError("run not found")
