import hashlib
import threading
from dataclasses import replace

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.dto.limits import InputLimits
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.recording_metrics import RecordingMetrics

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
MARKER = "WORKER-PROMPT-MARKER"


def task(prompt="hello world", warmup=1, measured=3):
    return BenchmarkTask(prompt, GenerationConfig(max_new_tokens=3), warmup, measured, None)


def measurer(execution=None):
    execution = execution or FakeModelExecution()
    execution.load(SPEC)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC), execution


def test_measure_returns_a_record_and_persists_nothing():
    m, ex = measurer()
    seen = []
    record = m.run(task(), None, lambda done, total: seen.append((done, total)))
    assert record.status == "completed" and len(record.observations) == 3
    assert seen == [(1, 3), (2, 3), (3, 3)]
    assert record.prompt_sha256 == hashlib.sha256(b"hello world").hexdigest()
    assert ex.calls.count("generate") == 4


def test_task_repr_hides_the_prompt():
    assert MARKER not in repr(task(prompt=MARKER))


def test_cancel_stops_before_the_next_generation():
    m, _ = measurer()
    cancel = threading.Event()
    cancel.set()
    record = m.run(task(), cancel)
    assert record.status == "cancelled" and record.observations == ()


class StubMeasurer:
    def __init__(self, record, gate):
        self.record = record
        self.gate = gate
        self.gate_running_inside = None
        self.tasks = []

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        self.gate_running_inside = self.gate.running
        self.tasks.append(task)
        return self.record


def make_runner(measurer_factory):
    execution = FakeModelExecution()
    lifecycle = ModelLifecycleService(execution, SPEC)
    lifecycle.load()
    gate = RequestGate(GateConfig(1, 0, 0.2))
    repo = InMemoryBenchmarkRepository()
    metrics = RecordingMetrics()
    inline, _ = measurer(FakeModelExecution())
    stub = measurer_factory(inline.run(task()), gate)
    runner = RunBenchmark(
        execution,
        InputLimits(1000, 8),
        gate,
        lifecycle,
        repo,
        FakeEnvironmentProbe(),
        SPEC,
        metrics=metrics,
        measurer=stub,
    )
    return runner, stub, repo, metrics


def test_run_benchmark_uses_the_injected_measurer():
    runner, stub, repo, _ = make_runner(StubMeasurer)
    record = runner.execute("hello world", GenerationConfig(max_new_tokens=3), 1, 3, "x")
    assert stub.gate_running_inside == 1
    assert repo.get(record.benchmark_id) == record
    assert stub.tasks[0].label == "x" and stub.tasks[0].prompt == "hello world"


def test_counts_runs_from_the_returned_record():
    def failed_stub(record, gate):
        failed = replace(
            record,
            status="failed",
            error_code="inference_failed",
            observations=record.observations[:2],
        )
        return StubMeasurer(failed, gate)

    runner, _, _, metrics = make_runner(failed_stub)
    runner.execute("hello world", GenerationConfig(max_new_tokens=3), 1, 3, None)
    assert (
        metrics.count(
            "inference_total", kind="benchmark_run", outcome="completed", error_code="none"
        )
        == 2
    )
    assert (
        metrics.count(
            "inference_total",
            kind="benchmark_run",
            outcome="failed",
            error_code="inference_failed",
        )
        == 1
    )
