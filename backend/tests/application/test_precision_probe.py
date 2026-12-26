from app.application.services.precision_probe import PrecisionAwareProbe
from app.domain.inference.precision import LoadedPrecision
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_environment_probe import FakeEnvironmentProbe
from tests.fakes.fake_model_execution import FakeModelExecution


def test_the_snapshot_adds_requested_and_resolved_precision():
    execution = FakeModelExecution()
    execution.load(ModelSpec("owner/name", "a" * 40), "bfloat16")
    snap = PrecisionAwareProbe(FakeEnvironmentProbe(), execution).snapshot()
    assert snap["precision"] == "bfloat16" and snap["resolved_dtype"] == "bfloat16"
    assert set(FakeEnvironmentProbe().snapshot()) <= set(snap)


def test_an_unloaded_engine_reports_not_loaded():
    snap = PrecisionAwareProbe(FakeEnvironmentProbe(), FakeModelExecution()).snapshot()
    assert snap["precision"] == "not loaded" and snap["resolved_dtype"] == "not loaded"


def test_the_checkpoint_precision_resolves_to_what_the_engine_reports():
    execution = FakeModelExecution(checkpoint_dtype="float16")
    execution.load(ModelSpec("owner/name", "a" * 40))
    snap = PrecisionAwareProbe(FakeEnvironmentProbe(), execution).snapshot()
    assert (snap["precision"], snap["resolved_dtype"]) == ("checkpoint", "float16")


def test_loaded_precision_is_a_value_object():
    assert LoadedPrecision("checkpoint", "bfloat16") == LoadedPrecision("checkpoint", "bfloat16")
