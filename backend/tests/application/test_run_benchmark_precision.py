import pytest

from app.application.dto.limits import InputLimits
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import InvalidBenchmarkConfigError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)


class RecordingWorker:
    def __init__(self, inner):
        self.inner, self.tasks = inner, []

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        self.tasks.append(task)
        return self.inner.run(task, cancel, on_progress, on_attempt, on_output)


def build():
    execution = FakeModelExecution()
    lifecycle = ModelLifecycleService(execution, SPEC)
    lifecycle.load()
    worker = RecordingWorker(MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC))
    runner = RunBenchmark(
        execution,
        InputLimits(max_prompt_chars=100, max_new_tokens=10),
        RequestGate(GateConfig(1, 1, 1.0)),
        lifecycle,
        InMemoryBenchmarkRepository(),
        FakeEnvironmentProbe(),
        SPEC,
        measurer=worker,
    )
    return runner, worker


def test_execute_passes_precision_and_capture_to_the_worker_task():
    runner, worker = build()
    got = []
    runner.execute(
        "hello", GenerationConfig(max_new_tokens=3), 0, 2, None,
        precision="checkpoint", on_output=lambda ids, same: got.append((ids, same)),
    )  # fmt: skip
    task = worker.tasks[0]
    assert task.precision == "checkpoint" and task.capture_output is True  # asked for explicitly
    assert got == [((0, 1, 2), True)]


def test_execute_without_on_output_does_not_capture():
    runner, worker = build()
    runner.execute("hello", GenerationConfig(max_new_tokens=3), 0, 2, None)
    # No precision asked for: the measuring engine uses the server's configured one.
    assert worker.tasks[0].capture_output is False and worker.tasks[0].precision is None


def test_an_unknown_precision_is_refused_before_anything_runs():
    runner, worker = build()
    with pytest.raises(InvalidBenchmarkConfigError):
        runner.execute("hello", GenerationConfig(max_new_tokens=3), 0, 2, None, precision="fp8")
    assert worker.tasks == []
