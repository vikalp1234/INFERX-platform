import threading

import pytest

from app.application.services.model_lifecycle import ModelLifecycleService
from app.domain.exceptions import (
    ModelBusyError,
    ModelLoadError,
    ModelLoadingError,
    ModelNotLoadedError,
)
from app.domain.models.lifecycle import ModelState
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a10cc1512eabd3dde888204e902eca88bddb4951")


def make(**fake_kwargs):
    fake = FakeModelExecution(**fake_kwargs)
    return ModelLifecycleService(fake, SPEC), fake


def test_load_success_goes_ready():
    service, fake = make()
    service.load()
    assert service.state is ModelState.READY
    assert fake.is_loaded()


def test_load_failure_goes_error_and_retry_succeeds():
    service, fake = make(fail_load=True)
    with pytest.raises(ModelLoadError):
        service.load()
    assert service.state is ModelState.ERROR
    fake.fail_load = False
    service.load()
    assert service.state is ModelState.READY


def test_double_load_is_idempotent():
    service, fake = make()
    service.load()
    service.load()
    assert fake.calls.count("load") == 1


def test_unload_goes_unloaded_and_is_idempotent():
    service, fake = make()
    service.load()
    service.unload()
    service.unload()
    assert service.state is ModelState.UNLOADED
    assert not fake.is_loaded()
    assert fake.calls.count("unload") == 1


def test_unload_from_error_state():
    service, _ = make(fail_load=True)
    with pytest.raises(ModelLoadError):
        service.load()
    service.unload()
    assert service.state is ModelState.UNLOADED


def test_inference_marks_busy_then_ready():
    service, _ = make()
    service.load()
    with service.inference():
        assert service.state is ModelState.BUSY
        assert service.active_inferences == 1
    assert service.state is ModelState.READY
    assert service.active_inferences == 0


def test_inference_returns_to_ready_when_body_raises():
    service, _ = make()
    service.load()
    with pytest.raises(RuntimeError), service.inference():
        raise RuntimeError("boom")
    assert service.state is ModelState.READY


def test_concurrent_inferences_stay_busy_until_both_end():
    service, _ = make()
    service.load()
    first, second = service.inference(), service.inference()
    first.__enter__()
    second.__enter__()
    assert service.active_inferences == 2
    first.__exit__(None, None, None)
    assert service.state is ModelState.BUSY
    second.__exit__(None, None, None)
    assert service.state is ModelState.READY


def test_unload_and_load_during_inference_are_refused_without_interrupting_it():
    service, fake = make()
    service.load()
    with service.inference():
        with pytest.raises(ModelBusyError):
            service.unload()
        with pytest.raises(ModelBusyError):
            service.load()
        assert fake.is_loaded()
        assert service.state is ModelState.BUSY
    service.unload()
    assert service.state is ModelState.UNLOADED


def test_load_while_loading_raises_model_loading():
    gate = threading.Event()
    service, fake = make(load_gate=gate)
    errors: list[Exception] = []
    thread = threading.Thread(target=lambda: service.load(), daemon=True)
    thread.start()
    assert fake.load_entered.wait(2)
    assert service.state is ModelState.LOADING
    with pytest.raises(ModelLoadingError):
        service.load()
    with pytest.raises(ModelLoadingError):
        service.unload()
    with pytest.raises(ModelLoadingError):
        with service.inference():
            pass
    gate.set()
    thread.join(2)
    assert errors == []
    assert service.state is ModelState.READY


@pytest.mark.parametrize("setup_error", [False, True])
def test_inference_when_not_loaded_raises_not_loaded(setup_error):
    service, _ = make(fail_load=setup_error)
    if setup_error:
        with pytest.raises(ModelLoadError):
            service.load()
    with pytest.raises(ModelNotLoadedError):
        with service.inference():
            pass


def wait_until(predicate, timeout=2.0):
    import time

    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.005)
    return predicate()


def make_timed(load_timeout=None, unload_timeout=None, **fake_kwargs):
    fake = FakeModelExecution(**fake_kwargs)
    return ModelLifecycleService(fake, SPEC, load_timeout, unload_timeout), fake


def test_load_timeout_marks_error_and_a_late_completion_unloads_again():
    from app.domain.exceptions import ModelLoadTimeoutError

    gate = threading.Event()
    service, fake = make_timed(load_timeout=0.2, load_gate=gate)
    with pytest.raises(ModelLoadTimeoutError):
        service.load()
    assert service.state is ModelState.ERROR
    gate.set()  # the abandoned load now finishes successfully...
    assert wait_until(lambda: fake.calls.count("unload") == 1)  # ...and is undone
    assert not fake.is_loaded()
    assert service.state is ModelState.ERROR  # a stale completion never flips the state
    service.load()  # retry works (gate is open now)
    assert service.state is ModelState.READY
    assert fake.is_loaded()


def test_late_completion_does_not_unload_a_newer_load():
    from app.domain.exceptions import ModelLoadTimeoutError

    gate = threading.Event()
    service, fake = make_timed(load_timeout=0.2, load_gate=gate)
    with pytest.raises(ModelLoadTimeoutError):
        service.load()
    fake.load_gate = None  # the retry's load is fast
    service.load()  # newer attempt while the first is still blocked
    assert service.state is ModelState.READY
    gate.set()
    assert wait_until(lambda: fake.calls.count("load") == 2)
    import time

    time.sleep(0.1)
    assert fake.calls.count("unload") == 0
    assert fake.is_loaded()
    assert service.state is ModelState.READY


def test_fast_load_within_timeout_is_unchanged_and_errors_propagate():
    service, fake = make_timed(load_timeout=5.0)
    service.load()
    assert service.state is ModelState.READY
    failing, _ = make_timed(load_timeout=5.0, fail_load=True)
    with pytest.raises(ModelLoadError):
        failing.load()
    assert failing.state is ModelState.ERROR


def test_unload_timeout_marks_error():
    from app.domain.exceptions import ModelUnloadTimeoutError

    gate = threading.Event()
    service, fake = make_timed(unload_timeout=0.2, unload_gate=gate)
    service.load()
    with pytest.raises(ModelUnloadTimeoutError):
        service.unload()
    assert service.state is ModelState.ERROR
    gate.set()
    assert wait_until(lambda: not fake.is_loaded())
    service.unload()  # from ERROR, now fast
    assert service.state is ModelState.UNLOADED
