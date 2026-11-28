"""Real-uvicorn test: unloading during an active SSE stream is refused and does not break it."""

import httpx

from tests.fakes.fake_model_execution import FakeModelExecution
from tests.integration.test_stream_disconnect import running_server, wait_for


def test_unload_during_stream_is_409_and_stream_still_completes():
    fake = FakeModelExecution(delay_s=0.05, n_pieces=30)
    with running_server(fake, model_control_enabled=True) as (url, container):
        events: list[str] = []
        unload_status: list[int] = []
        body = {"prompt": "hello", "max_new_tokens": 30}
        with httpx.stream("POST", f"{url}/v1/generate/stream", json=body, timeout=10) as response:
            for line in response.iter_lines():
                if line.startswith("event: "):
                    events.append(line.removeprefix("event: "))
                if len(events) == 3 and not unload_status:
                    reply = httpx.post(f"{url}/v1/model/unload", timeout=5)
                    unload_status.append(reply.status_code)
                    assert reply.json()["error"]["code"] == "model_busy"
        assert unload_status == [409]
        assert events[-1] == "done" and events.count("done") == 1
        assert wait_for(lambda: container.lifecycle.state.value == "ready")
        assert httpx.post(f"{url}/v1/model/unload", timeout=5).status_code == 200
