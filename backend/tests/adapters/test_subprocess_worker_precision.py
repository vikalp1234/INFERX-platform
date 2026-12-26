from dataclasses import replace

from app.adapters.outbound.worker.subprocess_worker import SubprocessBenchmarkWorker
from app.application.dto.benchmark_task import BenchmarkTask
from app.domain.inference.generation import GenerationConfig
from tests.fakes import worker_targets as targets

TASK = BenchmarkTask("hello world", GenerationConfig(max_new_tokens=3), 1, 3, None)


def worker(target):
    return SubprocessBenchmarkWorker(target, 20.0, 60.0, 0.6)


def test_the_child_loads_the_precision_the_task_asks_for():
    record = worker(targets.loads_task_precision).run(replace(TASK, precision="float16"))
    assert record.environment["precision"] == "float16"
    assert record.environment["resolved_dtype"] == "float16"


def test_the_output_ids_reach_the_parent_through_on_output():
    seen = []
    worker(targets.loads_task_precision).run(
        replace(TASK, capture_output=True),
        None,
        None,
        None,
        lambda ids, same: seen.append((ids, same)),
    )
    assert seen == [((0, 1, 2), True)]


def test_a_run_that_does_not_capture_sends_no_output():
    seen = []
    worker(targets.loads_task_precision).run(TASK, None, None, None, lambda *a: seen.append(a))
    assert seen == []
