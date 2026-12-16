import threading

import pytest

from app.application.services.model_lifecycle import ModelLifecycleService
from app.domain.exceptions import ModelLoadError, ModelLoadTimeoutError, ModelUnloadTimeoutError
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.recording_metrics import RecordingMetrics

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a" * 40)


def make(m, load_timeout=None, unload_timeout=None, **fake_kwargs):
    fake = FakeModelExecution(**fake_kwargs)
    return ModelLifecycleService(fake, SPEC, load_timeout, unload_timeout, metrics=m), fake


def test_load_and_unload_durations_observed():
    m = RecordingMetrics()
    service, _ = make(m)
    service.load()
    service.load()  # already ready: no second observation
    service.unload()
    assert len(m.observed("model_load_ms")) == 1 and len(m.observed("model_unload_ms")) == 1
    assert m.observed("model_load_ms")[0] >= 0


def test_failed_and_timed_out_ops_counted_with_outcome():
    m = RecordingMetrics()
    service, _ = make(m, fail_load=True)
    with pytest.raises(ModelLoadError):
        service.load()
    assert m.count("model_op_failures_total", op="load", outcome="failed") == 1
    assert m.observed("model_load_ms") == []

    m = RecordingMetrics()
    gate = threading.Event()
    service, _ = make(m, load_timeout=0.1, load_gate=gate)
    with pytest.raises(ModelLoadTimeoutError):
        service.load()
    gate.set()
    assert m.count("model_op_failures_total", op="load", outcome="timeout") == 1

    m = RecordingMetrics()
    unload_gate = threading.Event()
    service, _ = make(m, unload_timeout=0.1, unload_gate=unload_gate)
    service.load()
    with pytest.raises(ModelUnloadTimeoutError):
        service.unload()
    unload_gate.set()
    assert m.count("model_op_failures_total", op="unload", outcome="timeout") == 1
