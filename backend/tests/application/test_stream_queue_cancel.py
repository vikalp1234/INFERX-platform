import threading
import time

from app.application.dto.limits import InputLimits
from app.application.services.request_gate import GateConfig, RequestGate
from app.application.use_cases.stream_generation import StreamGeneration
from app.domain.exceptions import RequestCancelledError
from app.domain.inference.generation import GenerationConfig
from app.domain.models.model_spec import ModelSpec
from tests.fakes.fake_model_execution import FakeModelExecution

SPEC = ModelSpec("HuggingFaceTB/SmolLM2-360M-Instruct", "a10cc1512eabd3dde888204e902eca88bddb4951")
LIMITS = InputLimits(max_prompt_chars=4000, max_new_tokens=256)


def test_queued_stream_that_is_cancelled_never_takes_a_slot_or_runs_the_model():
    fake = FakeModelExecution(delay_s=0.05, n_pieces=40)
    fake.load(SPEC)
    gate = RequestGate(GateConfig(1, 1, 30.0))
    uc = StreamGeneration(fake, LIMITS, gate)
    config = GenerationConfig(max_new_tokens=40)

    first = uc.execute("hello", config)
    next(first)  # first stream now holds the only slot
    cancel = threading.Event()
    second = uc.execute("hello", config, cancel)
    outcome: list[object] = []

    def drain():
        try:
            list(second)
            outcome.append("finished")
        except Exception as exc:
            outcome.append(exc)

    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    deadline = time.monotonic() + 2
    while gate.waiting != 1 and time.monotonic() < deadline:
        time.sleep(0.005)
    assert gate.waiting == 1
    started = time.monotonic()
    cancel.set()
    thread.join(1.0)
    assert not thread.is_alive()
    assert time.monotonic() - started < 0.5
    assert isinstance(outcome[0], RequestCancelledError)
    assert gate.waiting == 0
    assert gate.running == 1
    assert fake.calls.count("stream_generate") == 1  # only the first stream reached the model
    first.close()
    assert gate.running == 0
