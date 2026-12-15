import json
import logging
import sqlite3
import time

from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository
from tests.fakes.reduced_model_execution import ReducedModelExecution

PROV = {"name": "mine", "source": "unit test", "licence": "test-only"}
S_PROMPT, S_REF, S_OUT = "SENTINEL-PROMPT-7f3a", "SENTINEL-REF-7f3a", "SENTINEL-OUT-7f3a"


class EchoExecution(FakeModelExecution):
    def _pieces(self, config):
        return [S_OUT]


def make_client(fake=None, loaded=True, **settings):
    fake = fake or FakeModelExecution()
    settings.setdefault("max_new_tokens", 8)
    container = build_container(
        Settings(_env_file=None, **settings),
        fake,
        evaluation_repository=InMemoryEvaluationRepository(),
    )
    if loaded:
        container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), fake, container


def jsonl(*pairs):
    return "\n".join(json.dumps({"prompt": p, "reference": r}) for p, r in pairs) + "\n"


def start(client, **overrides):
    body = {"sample_dataset": "sample-arithmetic-v1", "evaluator": "contains", "max_new_tokens": 3}
    body.update(overrides)
    return client.post("/v1/evaluations/jobs", json=body)


def poll(client, job_id, statuses, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/v1/evaluations/jobs/{job_id}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.01)
    raise AssertionError(body)


def run_to_completion(client, **overrides):
    job = start(client, **overrides).json()
    return poll(client, job["job_id"], {"completed"})["evaluation_id"]


def keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from keys(v)


def test_sample_dataset_runs_and_the_record_has_twenty_scored_items():
    client, _, _ = make_client()
    response = start(client)
    assert response.status_code == 202
    assert set(response.json()) == {
        "job_id", "status", "created_at", "label", "completed_items", "total_items",
        "evaluation_id", "error_code",
    }  # fmt: skip
    final = poll(client, response.json()["job_id"], {"completed"})
    assert final["completed_items"] == 20
    record = client.get(f"/v1/evaluations/{final['evaluation_id']}").json()
    assert len(record["items"]) == 20 and record["summary"]["n_scored"] == 20
    assert record["protocol_version"] == "inferx-eval-1" and record["status"] == "completed"
    assert record["dataset"]["name"] == "sample-arithmetic-v1" and record["limitations"]
    assert record["summary"]["ttft_ms"]["p50"]["n"] == 20
    listing = client.get("/v1/evaluations/jobs").json()
    assert [j["job_id"] for j in listing["items"]] == [response.json()["job_id"]]


def test_uploaded_dataset_round_trip_with_provenance_and_no_text_keys():
    client, _, _ = make_client()
    text = jsonl(("q1", "fake output text"), ("q2", "nope"))
    eid = run_to_completion(client, sample_dataset=None, dataset=text, provenance=PROV,
                            evaluator="exact_match")  # fmt: skip
    record = client.get(f"/v1/evaluations/{eid}").json()
    import hashlib

    assert record["dataset"] == {**PROV, "sha256": hashlib.sha256(text.encode()).hexdigest(),
                                 "item_count": 2}  # fmt: skip
    assert [i["score"] for i in record["items"]] == [1.0, 0.0]
    assert record["summary"]["score_mean"] == 0.5
    assert not {"prompt", "reference", "text"} & set(keys(record))


def test_invalid_dataset_422_names_the_line_and_does_not_echo():
    client, _, container = make_client()
    text = jsonl(("ok", "ok")) + json.dumps({"prompt": S_PROMPT, "reference": 5}) + "\n"
    r = start(client, sample_dataset=None, dataset=text, provenance=PROV)
    assert_error(r, 422, "invalid_dataset")
    assert "line 2" in r.json()["error"]["message"] and S_PROMPT not in r.text
    assert client.get("/v1/evaluations/jobs").json()["items"] == []


def test_dataset_over_the_default_body_cap_is_accepted_on_the_evaluation_route():
    client, _, _ = make_client(max_prompt_chars=2500)
    big = jsonl(*[("w " * 1000, "x")] * 100)  # ~200 KB
    assert len(big.encode()) > 65536
    r = start(client, sample_dataset=None, dataset=big, provenance=PROV)
    assert r.status_code == 202
    poll(client, r.json()["job_id"], {"completed"})
    assert client.post("/v1/generate", json={"prompt": "x" * 200_000}).status_code == 413


def test_body_over_the_evaluation_cap_is_413_and_dataset_over_the_limit_is_422():
    client, _, _ = make_client(eval_max_dataset_bytes=1024)
    r = start(client, sample_dataset=None, dataset="x" * 70_000, provenance=PROV)
    assert_error(r, 413, "payload_too_large")
    r = start(client, sample_dataset=None, dataset=jsonl(("p" * 600, "r" * 600)), provenance=PROV)
    assert_error(r, 422, "invalid_dataset")


def test_item_count_limit_is_a_setting():
    client, *_ = make_client(eval_max_items=2)
    r = start(client, sample_dataset=None, dataset=jsonl(("a", "a"), ("b", "b"), ("c", "c")),
              provenance=PROV)  # fmt: skip
    assert_error(r, 422, "invalid_dataset")


def test_request_shape_errors_are_422_invalid_request():
    client, *_ = make_client()
    for overrides in (
        {"sample_dataset": None},  # neither dataset nor sample
        {"dataset": jsonl(("a", "a"))},  # both
        {"sample_dataset": None, "dataset": jsonl(("a", "a"))},  # no provenance
        {"evaluator": "regex"},
        {"sample_dataset": "nope"},
        {"label": "=bad"},
    ):
        assert_error(start(client, **overrides), 422, "invalid_request")


def test_unsupported_capability_is_422_before_any_state_changes():
    client, fake, container = make_client(ReducedModelExecution())
    r = start(client, temperature=0.5, top_k=5)
    assert_error(r, 422, "unsupported_capability")
    assert client.get("/v1/evaluations/jobs").json()["items"] == []
    assert client.get("/v1/evaluations").json()["total"] == 0
    assert "generate" not in fake.calls


def test_second_start_while_running_and_start_while_benchmark_running_are_429():
    client, _, _ = make_client(FakeModelExecution(generate_delay_s=0.05))
    first = start(client).json()
    assert_error(start(client), 429, "overloaded")
    client.post(f"/v1/evaluations/jobs/{first['job_id']}/cancel")
    poll(client, first["job_id"], {"cancelled"})
    bench = client.post(
        "/v1/benchmarks/jobs",
        json={"prompt": "hi", "max_new_tokens": 3, "warmup_runs": 0, "measured_runs": 20},
    )
    assert bench.status_code == 202
    assert_error(start(client), 429, "overloaded")
    client.post(f"/v1/benchmarks/jobs/{bench.json()['job_id']}/cancel")


def test_cancel_yields_a_cancelled_partial_record_that_compare_refuses():
    client, _, _ = make_client(FakeModelExecution(generate_delay_s=0.05))
    job = start(client).json()
    time.sleep(0.2)
    assert client.post(f"/v1/evaluations/jobs/{job['job_id']}/cancel").status_code == 200
    final = poll(client, job["job_id"], {"cancelled"})
    record = client.get(f"/v1/evaluations/{final['evaluation_id']}").json()
    assert record["status"] == "cancelled" and 0 < len(record["items"]) < 20
    assert record["summary"]["complete"] is False and record["summary"]["n_not_run"] > 0
    other = run_to_completion(client)
    r = client.get("/v1/evaluations/compare", params={"a": final["evaluation_id"], "b": other})
    assert_error(r, 422, "evaluations_not_comparable")
    assert r.json()["error"]["message"] == "an evaluation is incomplete"


def test_compare_ok_with_warnings_and_refuses_other_dataset_or_evaluator():
    client, _, _ = make_client()
    a = run_to_completion(client)
    b = run_to_completion(client, max_new_tokens=2)
    cmp = client.get("/v1/evaluations/compare", params={"a": a, "b": b})
    assert cmp.status_code == 200
    body = cmp.json()
    assert [m["metric"] for m in body["metrics"]] == ["score", "pass_rate", "ttft_ms", "total_ms"]
    assert "generation config differs" in body["warnings"]
    other = run_to_completion(client, sample_dataset=None, dataset=jsonl(("q", "r")),
                              provenance=PROV)  # fmt: skip
    r = client.get("/v1/evaluations/compare", params={"a": a, "b": other})
    assert_error(r, 422, "evaluations_not_comparable")
    assert r.json()["error"]["message"] == "datasets differ"
    c = run_to_completion(client, evaluator="token_f1")
    r = client.get("/v1/evaluations/compare", params={"a": a, "b": c})
    assert r.json()["error"]["message"] == "evaluators differ"


def test_export_json_and_markdown_and_history_paging():
    client, _, _ = make_client()
    ids = [run_to_completion(client) for _ in range(3)]
    j = client.get(f"/v1/evaluations/{ids[0]}/export", params={"format": "json"})
    assert j.status_code == 200 and f"evaluation-{ids[0]}.json" in j.headers["content-disposition"]
    assert j.json()["manifest"]["protocol_version"] == "inferx-eval-1"
    assert not {"prompt", "reference", "text"} & set(keys(j.json()))
    m = client.get(f"/v1/evaluations/{ids[0]}/export", params={"format": "md"})
    assert m.status_code == 200 and m.headers["content-type"].startswith("text/markdown")
    assert "inferx-eval-1" in m.text
    page = client.get("/v1/evaluations", params={"limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["limit"] == 2


def test_404_codes():
    client, *_ = make_client()
    assert_error(client.get("/v1/evaluations/nope"), 404, "evaluation_not_found")
    assert_error(client.get("/v1/evaluations/nope/export"), 404, "evaluation_not_found")
    assert_error(client.get("/v1/evaluations/jobs/nope"), 404, "evaluation_job_not_found")
    assert_error(client.post("/v1/evaluations/jobs/nope/cancel"), 404, "evaluation_job_not_found")
    r = client.get("/v1/evaluations/compare", params={"a": "x", "b": "y"})
    assert_error(r, 404, "evaluation_not_found")


def test_evaluators_and_samples_listing():
    client, *_ = make_client()
    evaluators = client.get("/v1/evaluators").json()["items"]
    assert [e["name"] for e in evaluators] == ["exact_match", "contains", "token_f1"]
    assert all(e["version"] == "1" and e["limitations"] for e in evaluators)
    samples = client.get("/v1/evaluations/samples").json()["items"]
    assert samples[0]["id"] == "sample-arithmetic-v1" and samples[0]["item_count"] == 20
    assert "prompt" not in set(keys(samples))


def test_unloaded_model_ends_the_job_failed_without_a_record():
    client, *_ = make_client(loaded=False)
    job = start(client).json()
    final = poll(client, job["job_id"], {"failed"})
    assert final["error_code"] == "model_not_loaded" and final["evaluation_id"] is None
    assert client.get("/v1/evaluations").json()["total"] == 0


def test_no_dataset_or_output_text_in_logs_database_exports_or_errors(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    db = tmp_path / "privacy.db"
    container = build_container(
        Settings(_env_file=None, database_url=f"sqlite:///{db}", max_new_tokens=8),
        EchoExecution(),
    )
    container.load_model.execute()
    texts = []
    with TestClient(create_app(container), raise_server_exceptions=False) as client:
        text = jsonl((S_PROMPT, S_REF), (S_PROMPT, S_REF))
        eid = run_to_completion(client, sample_dataset=None, dataset=text, provenance=PROV)
        texts.append(client.get(f"/v1/evaluations/{eid}").text)
        texts.append(client.get(f"/v1/evaluations/{eid}/export", params={"format": "json"}).text)
        texts.append(client.get(f"/v1/evaluations/{eid}/export", params={"format": "md"}).text)
        texts.append(client.get("/v1/evaluations").text)
        bad = json.dumps({"prompt": S_PROMPT, "reference": 5})
        err = start(client, sample_dataset=None, dataset=bad, provenance=PROV)
        assert err.status_code == 422
        texts.append(err.text)
    with sqlite3.connect(db) as conn:
        texts.append("\n".join(conn.iterdump()))
    texts.append(caplog.text)
    for blob in texts:
        for s in (S_PROMPT, S_REF, S_OUT):
            assert s not in blob
