from tests.contract.run_repository_contract import RunRepositoryContract
from tests.fakes.in_memory_run_repository import InMemoryRunRepository


class TestInMemoryRunRepository(RunRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryRunRepository()
