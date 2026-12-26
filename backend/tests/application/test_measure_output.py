import threading

import pytest

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.use_cases.measure_benchmark import MeasureBenchmark
from app.domain.exceptions import InvalidBenchmarkConfigError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)


def task(**over):
    base = dict(
        prompt="hello world", config=GenerationConfig(max_new_tokens=3), warmup_runs=1,
        measured_runs=3, label=None,
    )  # fmt: skip
    return BenchmarkTask(**{**base, **over})


def measurer(execution=None, precision="checkpoint"):
    execution = execution or FakeModelExecution()
    execution.load(SPEC, precision)
    return MeasureBenchmark(execution, FakeEnvironmentProbe(), SPEC)


def test_captured_output_is_reported_once_after_the_measured_runs():
    seen = []
    record = measurer().run(
        task(capture_output=True), None, None, None, lambda ids, same: seen.append((ids, same))
    )
    assert seen == [((0, 1, 2), True)] and len(record.observations) == 3


def test_runs_that_differ_from_the_first_are_reported_as_not_the_same():
    seen = []
    measurer(FakeModelExecution(diverge_after=3)).run(
        task(capture_output=True), None, None, None, lambda ids, same: seen.append((ids, same))
    )
    assert seen == [((0, 1, 2), False)]


def test_nothing_is_reported_unless_capture_is_asked_for():
    seen = []
    measurer().run(task(), None, None, None, lambda ids, same: seen.append(ids))
    assert seen == []


def test_the_record_never_holds_the_output_ids():
    record = measurer().run(task(capture_output=True), None, None, None, lambda *_: None)
    assert "token_ids" not in repr(record) and "(0, 1, 2)" not in repr(record)


def test_a_cancelled_run_reports_no_output():
    cancel = threading.Event()
    cancel.set()
    seen = []
    measurer().run(task(capture_output=True), cancel, None, None, lambda *a: seen.append(a))
    assert seen == []


def test_a_task_precision_other_than_the_loaded_one_is_refused_before_generating():
    execution = FakeModelExecution()
    m = measurer(execution, "bfloat16")
    with pytest.raises(InvalidBenchmarkConfigError):
        m.run(task(precision="float16"))
    assert "generate" not in execution.calls


def test_a_task_without_a_precision_is_accepted_whatever_is_loaded():
    measurer(precision="float16").run(task(precision=None))


def test_the_loaded_precision_and_checkpoint_are_accepted():
    measurer(precision="float32").run(task(precision="float32"))
    measurer().run(task(precision="checkpoint"))


def test_a_checkpoint_task_is_refused_on_an_engine_loaded_in_another_precision():
    with pytest.raises(InvalidBenchmarkConfigError):
        measurer(precision="float16").run(task(precision="checkpoint"))
