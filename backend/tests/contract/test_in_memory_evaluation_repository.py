from tests.contract.evaluation_repository_contract import EvaluationRepositoryContract
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository


class TestInMemoryEvaluationRepository(EvaluationRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryEvaluationRepository()
