from app.application.dto.benchmark_task import BenchmarkTask
from app.application.services.retrying_benchmark_worker import RetryingBenchmarkWorker
from app.domain.exceptions import WorkerCrashedError
from app.domain.inference.generation import GenerationConfig
from tests.application.test_retrying_benchmark_worker import Scripted

TASK = BenchmarkTask("hello", GenerationConfig(max_new_tokens=3), 0, 2, None, capture_output=True)


class Reporting(Scripted):
    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        self.calls += 1
        if on_output is not None:
            on_output((self.calls,), True)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return self.real.run(task, cancel, on_progress)


def test_output_is_passed_through_and_a_retry_reports_again():
    seen = []
    inner = Reporting(WorkerCrashedError("gone"), "ok")
    RetryingBenchmarkWorker(inner, 2, None).run(
        TASK, None, None, None, lambda ids, same: seen.append(ids)
    )
    assert seen == [(1,), (2,)]  # the caller keeps the last one
