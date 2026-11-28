from tests.contract.benchmark_repository_contract import BenchmarkRepositoryContract
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository


class TestInMemoryBenchmarkRepository(BenchmarkRepositoryContract):
    def make_repo(self, tmp_path):
        return InMemoryBenchmarkRepository()
