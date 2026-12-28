"""Regressions for defects an independent review found in the precision matrix."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.application.dto.limits import InputLimits
from app.application.dto.matrix import VariantResult
from app.application.services.exclusive_job_slot import ExclusiveJobSlot
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.precision_matrices import PrecisionMatrices
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.application.use_cases.read_matrix import ReadMatrix
from app.application.use_cases.run_benchmark import RunBenchmark
from app.domain.exceptions import (
    MatrixNotFoundError,
    MatrixRunningError,
    ModelBusyError,
    PersistenceUnavailableError,
)
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.application.regression_fixtures import record
from tests.application.test_precision_matrices import FakeRunner, build, run
from tests.application.test_read_matrix import done, matrix
from tests.contract.matrix_repository_contract import matrix as stored_matrix
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_matrix_repository import InMemoryMatrixRepository

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
CONFIG = GenerationConfig(max_new_tokens=3)


class EachPrecision:
    """Measures with a fake engine loaded in whatever precision the task names."""

    def run(self, task, cancel=None, on_progress=None, on_attempt=None, on_output=None):
        execution = FakeModelExecution()
        execution.load(SPEC, task.precision)
        measurer = MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)
        return measurer.run(task, cancel, on_progress, on_attempt, on_output)


def real_runner(loaded=True, on_add=None):
    lifecycle = ModelLifecycleService(FakeModelExecution(), SPEC)
    if loaded:
        lifecycle.load()

    class Repo(InMemoryBenchmarkRepository):
        def add(self, rec):
            super().add(rec)
            if on_add is not None:
                on_add(gate, lifecycle)

    gate = RequestGate(GateConfig(1, 1, 1.0))
    runner = RunBenchmark(
        FakeModelExecution(), InputLimits(max_prompt_chars=100, max_new_tokens=10), gate,
        lifecycle, Repo(), FakeEnvironmentProbe(), SPEC, measurer=EachPrecision(),
    )  # fmt: skip
    return runner, gate, lifecycle


def service_for(runner):
    return PrecisionMatrices(runner, InMemoryMatrixRepository(), ExclusiveJobSlot(), True)


def test_the_gate_and_the_model_stay_busy_between_variants():
    seen = []

    def between(gate, lifecycle):
        with pytest.raises(ModelBusyError):
            lifecycle.unload()
        seen.append(gate.running)

    runner, gate, _ = real_runner(on_add=between)
    result = run(service_for(runner), ["bfloat16", "float16"])
    assert [v.status for v in result.variants] == ["completed"] * 3
    assert seen == [1, 1, 1] and gate.running == 0


def test_a_matrix_without_a_loaded_model_says_so():
    runner, gate, _ = real_runner(loaded=False)
    result = run(service_for(runner), ["bfloat16"])
    assert (result.status, result.error_code) == ("failed", "model_not_loaded")
    assert [v.status for v in result.variants] == ["skipped", "skipped"]
    assert gate.running == 0


def test_a_variant_failure_without_a_code_of_its_own_is_still_named():
    runner = FakeRunner(script={"bfloat16": PersistenceUnavailableError("x")})
    result = run(build(runner)[0], ["bfloat16"])
    assert result.variants[1].error_code == "persistence_unavailable"


def test_a_finished_matrix_can_be_deleted_and_a_running_one_cannot():
    import threading

    gate = threading.Event()
    service, repo = build(FakeRunner(gate=gate))
    view = service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    with pytest.raises(MatrixRunningError):
        service.delete(view.matrix_id)
    gate.set()
    assert service.wait_idle(10)
    service.delete(view.matrix_id)
    assert repo.get(view.matrix_id) is None
    with pytest.raises(MatrixNotFoundError):
        service.get(view.matrix_id)
    with pytest.raises(MatrixNotFoundError):
        service.delete(view.matrix_id)


def reader(variants, records, status="completed"):
    benchmarks = InMemoryBenchmarkRepository()
    for r in records:
        benchmarks.add(r)
    matrices = InMemoryMatrixRepository()
    matrices.save(replace(matrix(variants), status=status))
    return ReadMatrix(matrices, benchmarks)


def shorter(rec, tokens):
    observations = tuple(replace(o, output_tokens=tokens) for o in rec.observations)
    return replace(rec, observations=observations)


def test_total_time_is_not_compared_when_the_outputs_differ_in_length():
    report = reader(
        [done("float32", "ref"), done("bfloat16", "short"), done("float16", "same")],
        [record("ref", 200.0), shorter(record("short", 50.0, seed=2), 1), record("same", 200.0)],
    ).execute("m1")
    assert {j.metric for j in report.speed["bfloat16"]} == {"ttft_ms", "tpot_ms", "decode_tps"}
    assert report.lengths_differ == {"bfloat16": True, "float16": False}
    assert "total_ms" in {j.metric for j in report.speed["float16"]}


def test_every_completed_variant_has_medians_even_with_too_few_runs_to_judge():
    report = reader(
        [done("float32", "ref"), done("bfloat16", "two")],
        [record("ref", 100.0, n=2), record("two", 100.0, n=2)],
    ).execute("m1")
    assert set(report.medians) == {"float32", "bfloat16"}
    assert report.medians["float32"]["total_ms"] > 0


def test_no_verdict_is_computed_while_the_matrix_is_still_measuring():
    pending = VariantResult("float16", "pending", None, None, None, None, None)
    report = reader(
        [done("float32", "ref"), done("bfloat16", "b"), pending],
        [record("ref"), record("b")],
        status="running",
    ).execute("m1")
    assert report.speed == {} and set(report.medians) == {"float32", "bfloat16"}


def test_a_full_store_is_refused_with_its_own_error():
    from app.domain.exceptions import MatrixLimitError

    service, repo = build(FakeRunner())
    for i in range(50):
        repo.save(stored_matrix(f"old{i}", "failed"))
    with pytest.raises(MatrixLimitError):
        service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    service.delete("old0")
    service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    assert service.wait_idle(10)


def test_an_environment_read_while_unloaded_is_not_remembered():
    from app.application.services.run_recorder import RunRecorder
    from tests.fakes.in_memory_run_repository import InMemoryRunRepository

    class Probe:
        value = "not loaded"

        def snapshot(self):
            return {"precision": self.value}

    probe, runs = Probe(), InMemoryRunRepository()
    recorder = RunRecorder(runs, probe, SPEC, clock=lambda: datetime.now(UTC))
    recorder.record_cancelled("generate", "r1", CONFIG, None)
    probe.value = "float16"
    recorder.record_cancelled("generate", "r2", CONFIG, None)
    assert runs.get("r2").environment["precision"] == "float16"


def test_delete_is_refused_while_the_final_save_is_still_being_written():
    import threading
    import time

    release = threading.Event()

    class SlowFinalSave(InMemoryMatrixRepository):
        def save(self, rec):
            if rec.status == "completed":
                release.wait(10)
            super().save(rec)

    repo = SlowFinalSave()
    service = PrecisionMatrices(FakeRunner(), repo, ExclusiveJobSlot(), True, delete_wait_s=0.05)
    view = service.start("hello", CONFIG, 1, 5, None, ["bfloat16"])
    deadline = time.monotonic() + 5
    while service.get(view.matrix_id).status != "completed" and time.monotonic() < deadline:
        time.sleep(0.01)
    with pytest.raises(MatrixRunningError):
        service.delete(view.matrix_id)
    release.set()
    while repo.get(view.matrix_id).status != "completed" and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    service.delete(view.matrix_id)
    assert repo.get(view.matrix_id) is None
