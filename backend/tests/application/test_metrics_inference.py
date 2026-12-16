import threading

import pytest

from app.application.dto.limits import InputLimits
from app.application.services.model_lifecycle import ModelLifecycleService
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.services.run_recorder import RunRecorder
from app.application.use_cases.generate_text import GenerateText
from app.application.use_cases.run_benchmark import RunBenchmark
from app.application.use_cases.stream_generation import StreamGeneration
from app.domain.exceptions import InferenceFailedError
from app.domain.inference.generation import FinishReason, GenerationConfig, GenerationResult
from app.domain.inference.timings import GenerationTimings
from app.domain.models.model_spec import ModelSpec
from app.infrastructure.observability.metrics import InMemoryMetrics
from tests.application.evaluation_fixtures import CONFIG as EVAL_CONFIG
from tests.application.evaluation_fixtures import dataset
from tests.application.evaluation_fixtures import make as make_eval
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_run_repository import InMemoryRunRepository
from tests.fakes.recording_metrics import RecordingMetrics

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)
LIMITS = InputLimits(1000, 8)
CONFIG = GenerationConfig(max_new_tokens=3)
MS = 1_000_000
MARKER = "TEXT-MARKER-should-never-be-a-label"


def recorder(m):
    return RunRecorder(InMemoryRunRepository(), FakeEnvironmentProbe(), SPEC, metrics=m)


def result(text=MARKER):
    timings = GenerationTimings(0, (100 * MS, 150 * MS), 160 * MS)
    return GenerationResult(text, 5, 2, timings, FinishReason.LENGTH)


def stack(m, fake=None, **fake_kwargs):
    fake = fake or FakeModelExecution(**fake_kwargs)
    lifecycle = ModelLifecycleService(fake, SPEC)
    lifecycle.load()
    gate = RequestGate(GateConfig(1, 1, 1.0))
    rec = recorder(m)
    return fake, lifecycle, gate, rec


def test_generate_success_records_counter_and_three_histograms_by_kind():
    m = RecordingMetrics()
    rec = recorder(m)
    rec.record_success("generate", "r1", CONFIG, result())
    assert m.count("inference_total", kind="generate", outcome="completed", error_code="none") == 1
    assert m.observed("ttft_ms", kind="generate") == [100.0]
    assert m.observed("total_ms", kind="generate") == [160.0]
    assert m.observed("output_tokens", kind="generate") == [2]


def test_generate_failure_records_error_code_and_no_timing():
    m = RecordingMetrics()
    fake, lifecycle, gate, rec = stack(m, fail_generate=True)
    uc = GenerateText(fake, LIMITS, gate, lifecycle, rec)
    with pytest.raises(InferenceFailedError):
        uc.execute("hi", CONFIG)
    assert (
        m.count("inference_total", kind="generate", outcome="failed", error_code="inference_failed")
        == 1
    )
    assert m.observed("ttft_ms", kind="generate") == []


def test_foreign_exception_code_becomes_internal_error():
    m = RecordingMetrics()
    recorder(m).record_failure("generate", "r1", CONFIG, 503)  # type: ignore[arg-type]
    recorder(m).record_failure("stream", "r2", CONFIG, "x" * 200)
    assert (
        m.count("inference_total", kind="generate", outcome="failed", error_code="internal_error")
        == 1
    )
    assert (
        m.count("inference_total", kind="stream", outcome="failed", error_code="internal_error")
        == 1
    )


def test_stream_disconnect_is_cancelled_not_failed():
    m = RecordingMetrics()
    fake, lifecycle, gate, rec = stack(m, n_pieces=20, delay_s=0.01)
    stream = StreamGeneration(fake, LIMITS, gate, lifecycle, rec)
    items = stream.execute("hello", GenerationConfig(max_new_tokens=8), threading.Event())
    next(items)
    items.close()
    assert m.count("inference_total", kind="stream", outcome="cancelled", error_code="none") == 1
    assert (
        m.count("inference_total", kind="stream", outcome="failed", error_code="inference_failed")
        == 0
    )


def test_stream_completion_counts_once_with_timings():
    m = RecordingMetrics()
    fake, lifecycle, gate, rec = stack(m)
    stream = StreamGeneration(fake, LIMITS, gate, lifecycle, rec)
    list(stream.execute("hello", CONFIG, threading.Event()))
    assert m.count("inference_total", kind="stream", outcome="completed", error_code="none") == 1
    assert len(m.observed("ttft_ms", kind="stream")) == 1


def test_benchmark_run_and_evaluation_item_kinds():
    m = RecordingMetrics()
    fake = FakeModelExecution()
    lifecycle = ModelLifecycleService(fake, SPEC)
    lifecycle.load()
    bench = RunBenchmark(
        fake,
        LIMITS,
        RequestGate(GateConfig(1, 0, 0.5)),
        lifecycle,
        InMemoryBenchmarkRepository(),
        FakeEnvironmentProbe(),
        SPEC,
        metrics=m,
    )
    bench.execute("hello", CONFIG, 1, 3, None)
    assert (
        m.count("inference_total", kind="benchmark_run", outcome="completed", error_code="none")
        == 3
    )
    assert len(m.observed("ttft_ms", kind="benchmark_run")) == 3

    m = RecordingMetrics()
    runner, *_ = make_eval(metrics=m)
    runner.execute(dataset("a", "b"), "contains", EVAL_CONFIG, None)
    assert (
        m.count("inference_total", kind="evaluation_item", outcome="completed", error_code="none")
        == 2
    )

    m = RecordingMetrics()
    runner, *_ = make_eval(metrics=m, fail_generate=True)
    runner.execute(dataset("a"), "contains", EVAL_CONFIG, None)
    assert (
        m.count(
            "inference_total",
            kind="evaluation_item",
            outcome="failed",
            error_code="inference_failed",
        )
        == 1
    )


def test_no_label_or_event_contains_prompt_dataset_or_output_text():
    m = RecordingMetrics()
    fake, lifecycle, gate, rec = stack(m)
    GenerateText(fake, LIMITS, gate, lifecycle, rec).execute(f"{MARKER} prompt", CONFIG)
    list(StreamGeneration(fake, LIMITS, gate, lifecycle, rec).execute(f"{MARKER} p", CONFIG))
    runner, *_ = make_eval(metrics=m)
    runner.execute(dataset(MARKER, prompt=MARKER), "contains", EVAL_CONFIG, None)
    assert MARKER not in m.everything()


@pytest.mark.parametrize("path", ["generate", "stream", "benchmark", "evaluation", "gate"])
def test_a_failing_registry_never_changes_behaviour(path, monkeypatch):
    m = InMemoryMetrics(10)
    monkeypatch.setattr(m, "_validate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    fake, lifecycle, gate, rec = stack(m)
    gate._metrics = m  # the gate in this stack was built without it; inject the failing one
    if path == "generate":
        out = GenerateText(fake, LIMITS, gate, lifecycle, rec).execute("hi", CONFIG)
        assert out.text
    elif path == "stream":
        items = list(StreamGeneration(fake, LIMITS, gate, lifecycle, rec).execute("hi", CONFIG))
        assert items
    elif path == "benchmark":
        bench = RunBenchmark(
            fake, LIMITS, gate, lifecycle, InMemoryBenchmarkRepository(),
            FakeEnvironmentProbe(), SPEC, metrics=m,
        )  # fmt: skip
        assert bench.execute("hi", CONFIG, 0, 2, None).status == "completed"
    elif path == "evaluation":
        runner, *_ = make_eval(metrics=m)
        assert runner.execute(dataset("a"), "contains", EVAL_CONFIG, None).status == "completed"
    else:
        with gate.acquire():
            assert gate.running == 1
        assert gate.running == 0
    assert m.summary().errors >= 1
