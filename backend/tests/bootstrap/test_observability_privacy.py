import json
import logging

from app.infrastructure.observability.logging import configure_logging
from tests.bootstrap.test_api_benchmark_jobs import poll as poll_benchmark
from tests.bootstrap.test_api_evaluations import jsonl, poll
from tests.bootstrap.test_api_observability import make_client

MARKER = "PRIVATE-MARKER-3b7d"
PROV = {"name": "mine", "source": "unit test", "licence": "test-only"}


def test_markers_never_appear_in_summary_events_or_logs(caplog):
    caplog.set_level(logging.DEBUG)
    configure_logging("DEBUG", None)
    try:
        client, _, _ = make_client()
        client.post("/v1/generate", json={"prompt": f"{MARKER} prompt", "max_new_tokens": 3})
        stream = client.post(
            "/v1/generate/stream", json={"prompt": f"{MARKER} stream", "max_new_tokens": 3}
        )
        assert stream.status_code == 200
        bench = client.post(
            "/v1/benchmarks/jobs",
            json={"prompt": f"{MARKER} bench", "max_new_tokens": 3, "warmup_runs": 0,
                  "measured_runs": 1, "label": "marker-label"},
        )  # fmt: skip
        assert bench.status_code == 202
        # the job holds the request gate until it ends; starting the next one earlier is a 429 race
        poll_benchmark(client, bench.json()["job_id"], {"completed"})
        data = jsonl((f"{MARKER} question", f"{MARKER} answer"))
        ev = client.post(
            "/v1/evaluations/jobs",
            json={"dataset": data, "provenance": PROV, "evaluator": "contains",
                  "max_new_tokens": 3, "label": "marker-label"},
        )  # fmt: skip
        assert ev.status_code == 202
        poll(client, ev.json()["job_id"], {"completed"})
        client.get(f"/health?q={MARKER}", headers={"X-Request-ID": f"bad id {MARKER}"})
        client.get(f"/nope/{MARKER}?q={MARKER}")
        client.get(f"/v1/runs/{MARKER}")
        exports = []
        for b in client.get("/v1/benchmarks").json()["items"]:
            exports.append(
                client.get(f"/v1/benchmarks/{b['benchmark_id']}/export?format=json").text
            )
        for e in client.get("/v1/evaluations").json()["items"]:
            exports.append(
                client.get(f"/v1/evaluations/{e['evaluation_id']}/export?format=json").text
            )
        assert exports
        summary = client.get("/v1/observability/summary").json()
        events = client.get("/v1/observability/events?limit=200").json()
    finally:
        for h in list(logging.getLogger().handlers):
            if getattr(h, "_inferx", False):
                logging.getLogger().removeHandler(h)
    ours = [r for r in caplog.records if r.name.startswith("app")]  # not httpx's own URL log
    assert any(r.getMessage() == "http_request" for r in ours)  # the scan is not vacuous
    assert MARKER not in json.dumps(summary)
    assert MARKER not in json.dumps(events)
    assert not any(MARKER in r.getMessage() + repr(vars(r)) for r in ours)
    assert not any(MARKER in text for text in exports)
