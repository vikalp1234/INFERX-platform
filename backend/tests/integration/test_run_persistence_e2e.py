"""Real uvicorn + SQLite: runs persist, and no prompt/response text reaches the database file."""

from pathlib import Path

import httpx

from tests.fakes.fake_model_execution import FakeModelExecution
from tests.integration.test_stream_disconnect import running_server, wait_for

PROMPT_MARKER = "E2E-PROMPT-MARKER-7f3a"


def test_runs_persist_and_database_holds_no_text(tmp_path):
    db = tmp_path / "e2e.db"
    fake = FakeModelExecution()
    with running_server(fake, database_url=f"sqlite:///{db}") as (url, container):
        body = {"prompt": f"hello {PROMPT_MARKER}", "max_new_tokens": 3}
        assert httpx.post(f"{url}/v1/generate", json=body).status_code == 200
        stream = httpx.post(f"{url}/v1/generate/stream", json=body, timeout=10)
        assert "event: done" in stream.text
        assert wait_for(lambda: httpx.get(f"{url}/v1/runs").json()["total"] == 2)
        kinds = sorted(r["kind"] for r in httpx.get(f"{url}/v1/runs").json()["items"])
        assert kinds == ["generate", "stream"]
    blobs = [p.read_bytes() for p in Path(tmp_path).glob("e2e.db*") if p.is_file()]
    assert blobs, "database file missing"
    joined = b"".join(blobs)
    assert PROMPT_MARKER.encode() not in joined
    assert b"fake output text" not in joined
    assert b"inference_runs" in joined
