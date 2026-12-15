import logging
import re
import time

from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import MARKER, assert_error
from tests.contract.experiment_repository_contract import make_run
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository

PROMPT = f"{MARKER} hello world"
REPEAT = {
    "name": "repeat-1", "question": "Is it stable?", "kind": "repeat", "prompt": PROMPT,
    "warmup_runs": 0, "measured_runs": 3, "max_new_tokens": 3,
}  # fmt: skip
SWEEP = {
    "name": "sweep-1", "question": "Context cost?", "kind": "context_sweep",
    "sweep_targets": [64, 16], "warmup_runs": 0, "measured_runs": 2,
}  # fmt: skip


def make(fake=None, loaded=True, **settings):
    fake = fake or FakeModelExecution()
    experiments, benchmarks = InMemoryExperimentRepository(), InMemoryBenchmarkRepository()
    container = build_container(
        Settings(_env_file=None, **settings),
        fake,
        benchmark_repository=benchmarks,
        experiment_repository=experiments,
    )
    if loaded:
        container.load_model.execute()
    client = TestClient(create_app(container), raise_server_exceptions=False)
    return client, fake, container, experiments, benchmarks


def create(client, body=None):
    response = client.post("/v1/experiments", json=body or REPEAT)
    assert response.status_code == 201, response.text
    return response.json()


def wait_run(client, run_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/v1/experiment-runs/{run_id}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.01)
    raise AssertionError(body)


def test_create_repeat_returns_hash_and_length_but_never_the_prompt():
    client, *_ = make()
    body = create(client)
    assert body["kind"] == "repeat" and body["prompt_chars"] == len(PROMPT)
    assert re.fullmatch(r"[0-9a-f]{64}", body["prompt_sha256"])
    assert body["sweep_targets"] is None and body["config"]["max_new_tokens"] == 3
    for response in (
        client.get(f"/v1/experiments/{body['experiment_id']}"),
        client.get("/v1/experiments"),
    ):
        assert MARKER not in response.text and 'prompt"' not in response.text.replace("prompt_", "")


def test_create_sweep_sorts_targets_and_defaults_to_greedy_16_tokens():
    client, *_ = make()
    body = create(client, SWEEP)
    assert body["sweep_targets"] == [16, 64] and body["prompt_sha256"] is None
    assert body["config"]["max_new_tokens"] == 16 and body["config"]["temperature"] == 0.0
    assert body["sweep_filler_version"] == "sweep-filler-1" and body["sweep_filler"]


def test_invalid_create_bodies_are_422_envelopes_without_echoing_input():
    client, *_ = make()
    bad = [
        {**REPEAT, "name": "=cmd"},
        {**REPEAT, "question": ""},
        {k: v for k, v in REPEAT.items() if k != "prompt"},
        {**SWEEP, "prompt": PROMPT},
        {**SWEEP, "sweep_targets": [17]},
        {**SWEEP, "temperature": 0.7},
        {**REPEAT, "measured_runs": 201},
        {**REPEAT, "extra": 1},
        {**REPEAT, "max_new_tokens": 9999},
    ]
    for body in bad:
        response = client.post("/v1/experiments", json=body)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "invalid_request"
        assert MARKER not in response.text


def test_unknown_experiment_and_run_are_404_envelopes():
    client, *_ = make()
    assert_error(client.get("/v1/experiments/nope"), 404, "experiment_not_found")
    assert_error(client.delete("/v1/experiments/nope"), 404, "experiment_not_found")
    assert_error(client.get("/v1/experiments/nope/runs"), 404, "experiment_not_found")
    assert_error(client.post("/v1/experiments/nope/runs", json={}), 404, "experiment_not_found")
    assert_error(client.get("/v1/experiments/nope/results"), 404, "experiment_not_found")
    assert_error(client.get("/v1/experiments/nope/report"), 404, "experiment_not_found")
    assert_error(client.get("/v1/experiment-runs/nope"), 404, "experiment_run_not_found")
    assert_error(client.post("/v1/experiment-runs/nope/cancel"), 404, "experiment_run_not_found")


def test_repeat_run_completes_and_its_point_is_tagged_in_the_benchmark_list():
    client, *_ = make()
    exp = create(client)
    started = client.post(f"/v1/experiments/{exp['experiment_id']}/runs", json={"prompt": PROMPT})
    assert started.status_code == 202 and MARKER not in started.text
    run = started.json()
    assert set(run) == {
        "run_id", "experiment_id", "created_at", "finished_at", "status", "error_code",
        "points_planned", "points_done",
    }  # fmt: skip
    done = wait_run(client, run["run_id"])
    assert (done["status"], done["points_done"], done["error_code"]) == ("completed", 1, None)
    results = client.get(f"/v1/experiments/{exp['experiment_id']}/results").json()
    (point,) = results["points"]
    assert point["label"] == "repeat" and point["kv_cache_estimate"] is None
    assert point["benchmark"]["experiment_id"] == exp["experiment_id"]
    assert point["benchmark"]["experiment_run_id"] == run["run_id"]
    assert MARKER not in client.get("/v1/benchmarks").text
    listing = client.get("/v1/benchmarks").json()["items"]
    assert [b["experiment_id"] for b in listing] == [exp["experiment_id"]]
    runs = client.get(f"/v1/experiments/{exp['experiment_id']}/runs").json()["items"]
    assert [r["run_id"] for r in runs] == [run["run_id"]]


def test_ordinary_benchmarks_have_null_experiment_fields():
    client, *_ = make()
    body = client.post(
        "/v1/benchmarks", json={"prompt": "hi there", "max_new_tokens": 3, "measured_runs": 2}
    ).json()
    for key in ("experiment_id", "experiment_run_id", "point_index", "point_label",
                "kv_cache_estimate_bytes"):  # fmt: skip
        assert body[key] is None


def test_sweep_run_orders_points_and_marks_kv_as_derived():
    client, *_ = make()
    exp = create(client, SWEEP)
    run = client.post(f"/v1/experiments/{exp['experiment_id']}/runs", json={}).json()
    assert run["points_planned"] == 2
    assert wait_run(client, run["run_id"])["status"] == "completed"
    results = client.get(f"/v1/experiments/{exp['experiment_id']}/results").json()
    assert [p["label"] for p in results["points"]] == ["context=16 tokens", "context=64 tokens"]
    assert [p["target_prompt_tokens"] for p in results["points"]] == [16, 64]
    assert [p["benchmark"]["prompt_tokens"] for p in results["points"]] == [16, 64]
    for p in results["points"]:
        assert p["kv_cache_estimate"]["provenance"] == "derived"
        assert p["kv_cache_estimate"]["bytes"] == p["benchmark"]["kv_cache_estimate_bytes"] > 0
    assert results["percentile_method"] and isinstance(results["warnings"], list)


def test_wrong_prompt_is_422_prompt_hash_mismatch_and_starts_nothing():
    client, fake, *_ = make()
    exp = create(client)
    before = fake.calls.count("generate")
    response = client.post(
        f"/v1/experiments/{exp['experiment_id']}/runs", json={"prompt": f"{MARKER} different"}
    )
    assert_error(response, 422, "prompt_hash_mismatch")
    assert MARKER not in response.text and fake.calls.count("generate") == before
    assert client.get(f"/v1/experiments/{exp['experiment_id']}/runs").json()["items"] == []
    assert_error(
        client.post(f"/v1/experiments/{exp['experiment_id']}/runs", json={}), 422, "invalid_request"
    )


def test_sweep_start_without_a_loaded_model_is_409_model_not_loaded():
    client, *_ = make(loaded=False)
    exp = create(client, SWEEP)
    assert_error(
        client.post(f"/v1/experiments/{exp['experiment_id']}/runs", json={}),
        409,
        "model_not_loaded",
    )


def test_second_run_and_a_benchmark_job_are_429_while_one_runs():
    client, *_ = make(FakeModelExecution(generate_delay_s=0.05))
    exp = create(client, {**REPEAT, "measured_runs": 6})
    url = f"/v1/experiments/{exp['experiment_id']}/runs"
    first = client.post(url, json={"prompt": PROMPT}).json()
    assert_error(client.post(url, json={"prompt": PROMPT}), 429, "overloaded")
    job = {"prompt": "hello world", "max_new_tokens": 3, "measured_runs": 1}
    assert_error(client.post("/v1/benchmarks/jobs", json=job), 429, "overloaded")
    wait_run(client, first["run_id"])
    started = client.post("/v1/benchmarks/jobs", json=job)
    assert started.status_code == 202
    assert_error(client.post(url, json={"prompt": PROMPT}), 429, "overloaded")


def test_cancel_stops_the_run_and_partial_results_and_reports_stay_readable():
    client, *_ = make(FakeModelExecution(generate_delay_s=0.03))
    exp = create(client, {**SWEEP, "measured_runs": 60})
    eid = exp["experiment_id"]
    run = client.post(f"/v1/experiments/{eid}/runs", json={}).json()
    time.sleep(0.15)
    assert client.post(f"/v1/experiment-runs/{run['run_id']}/cancel").status_code == 200
    final = wait_run(client, run["run_id"])
    assert final["status"] == "cancelled" and final["points_done"] == 0
    results = client.get(f"/v1/experiments/{eid}/results").json()
    assert results["points"][0]["benchmark"]["status"] == "cancelled"
    assert any("cancelled" in w for w in results["warnings"])
    for fmt in ("md", "html"):
        assert (
            client.get(f"/v1/experiments/{eid}/report", params={"format": fmt}).status_code == 200
        )


def test_unloaded_model_during_a_repeat_run_marks_it_failed():
    client, fake, *_ = make(FakeModelExecution(generate_delay_s=0.02))
    exp = create(client, {**REPEAT, "measured_runs": 30})
    run = client.post(
        f"/v1/experiments/{exp['experiment_id']}/runs", json={"prompt": PROMPT}
    ).json()
    time.sleep(0.1)
    fake.unload()
    final = wait_run(client, run["run_id"])
    assert final["status"] == "failed" and final["error_code"] in {
        "model_not_loaded",
        "inference_failed",
    }  # noqa: E501


def test_results_run_id_selects_a_run_and_other_experiments_runs_are_404():
    client, *_ = make()
    a, b = create(client), create(client, {**REPEAT, "name": "repeat-2"})
    first = client.post(
        f"/v1/experiments/{a['experiment_id']}/runs", json={"prompt": PROMPT}
    ).json()
    wait_run(client, first["run_id"])
    second = client.post(
        f"/v1/experiments/{a['experiment_id']}/runs", json={"prompt": PROMPT}
    ).json()
    wait_run(client, second["run_id"])
    url = f"/v1/experiments/{a['experiment_id']}/results"
    assert client.get(url).json()["run"]["run_id"] == second["run_id"]
    assert (
        client.get(url, params={"run_id": first["run_id"]}).json()["run"]["run_id"]
        == first["run_id"]
    )  # noqa: E501
    assert_error(
        client.get(
            f"/v1/experiments/{b['experiment_id']}/results", params={"run_id": first["run_id"]}
        ),
        404,
        "experiment_run_not_found",
    )
    assert_error(
        client.get(f"/v1/experiments/{b['experiment_id']}/results"), 404, "experiment_run_not_found"
    )  # noqa: E501


def test_reports_have_the_right_headers_filename_headings_and_no_prompt():
    client, *_ = make()
    exp = create(client, {**REPEAT, "question": "<script>alert(1)</script> | x"})
    eid = exp["experiment_id"]
    wait_run(
        client, client.post(f"/v1/experiments/{eid}/runs", json={"prompt": PROMPT}).json()["run_id"]
    )
    md = client.get(f"/v1/experiments/{eid}/report")
    assert md.headers["content-type"] == "text/markdown; charset=utf-8"
    assert md.headers["content-disposition"] == f'attachment; filename="experiment-{eid}.md"'
    html = client.get(f"/v1/experiments/{eid}/report", params={"format": "html"})
    assert html.headers["content-type"] == "text/html; charset=utf-8"
    assert html.headers["content-disposition"] == f'attachment; filename="experiment-{eid}.html"'
    assert html.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in html.headers["content-security-policy"]
    for heading in ("Methodology", "Question", "Environment", "Generation configuration",
                    "Results", "Resources", "Warnings and failures", "Limitations"):  # fmt: skip
        assert heading in md.text and heading in html.text
    assert MARKER not in md.text and MARKER not in html.text
    assert "<script" not in html.text.lower() and "&lt;script&gt;" in html.text
    assert_error(
        client.get(f"/v1/experiments/{eid}/report", params={"format": "pdf"}),
        422,
        "invalid_request",
    )


def test_delete_is_409_while_running_then_204_removing_only_its_records():
    client, *_ = make(FakeModelExecution(generate_delay_s=0.04))
    exp = create(client, {**REPEAT, "measured_runs": 5})
    eid = exp["experiment_id"]
    run = client.post(f"/v1/experiments/{eid}/runs", json={"prompt": PROMPT}).json()
    assert_error(client.delete(f"/v1/experiments/{eid}"), 409, "experiment_running")
    wait_run(client, run["run_id"])
    time.sleep(0.05)
    client.post(
        "/v1/benchmarks", json={"prompt": "hi there", "max_new_tokens": 3, "measured_runs": 1}
    )
    assert len(client.get("/v1/benchmarks").json()["items"]) == 2
    assert client.delete(f"/v1/experiments/{eid}").status_code == 204
    remaining = client.get("/v1/benchmarks").json()["items"]
    assert len(remaining) == 1 and remaining[0]["experiment_id"] is None
    assert_error(client.get(f"/v1/experiments/{eid}"), 404, "experiment_not_found")
    assert_error(
        client.get(f"/v1/experiment-runs/{run['run_id']}"), 404, "experiment_run_not_found"
    )


def test_startup_recovery_marks_orphaned_running_rows_and_a_new_run_can_start():
    client, _, container, experiments, _ = make()
    exp = create(client)
    experiments.add_run(make_run("orphan", exp["experiment_id"]))
    with client:  # runs the lifespan: migrate + recover
        orphan = client.get("/v1/experiment-runs/orphan").json()
        assert (orphan["status"], orphan["error_code"]) == ("failed", "interrupted")
        run = client.post(
            f"/v1/experiments/{exp['experiment_id']}/runs", json={"prompt": PROMPT}
        ).json()
        assert wait_run(client, run["run_id"])["status"] == "completed"


def test_no_prompt_text_in_logs_across_a_full_flow(caplog):
    client, *_ = make()
    with caplog.at_level(logging.DEBUG):
        exp = create(client)
        eid = exp["experiment_id"]
        client.post(f"/v1/experiments/{eid}/runs", json={"prompt": f"{MARKER} wrong"})
        run = client.post(f"/v1/experiments/{eid}/runs", json={"prompt": PROMPT}).json()
        wait_run(client, run["run_id"])
        client.get(f"/v1/experiments/{eid}/report", params={"format": "html"})
    assert MARKER not in caplog.text


def test_active_runs_listing_requires_status_running_and_does_not_shadow_run_lookup():
    client, *_ = make(FakeModelExecution(generate_delay_s=0.05))
    assert client.get("/v1/experiment-runs?status=running").json() == {"items": []}
    exp = create(client, {**REPEAT, "measured_runs": 6})
    started = client.post(
        f"/v1/experiments/{exp['experiment_id']}/runs", json={"prompt": PROMPT}
    ).json()
    active = client.get("/v1/experiment-runs?status=running").json()["items"]
    assert [r["run_id"] for r in active] == [started["run_id"]]
    assert active[0]["status"] == "running"
    assert set(active[0]) == set(client.get(f"/v1/experiment-runs/{started['run_id']}").json())
    wait_run(client, started["run_id"])
    assert client.get("/v1/experiment-runs?status=running").json() == {"items": []}
    for url in ("/v1/experiment-runs?status=completed", "/v1/experiment-runs"):
        assert_error(client.get(url), 422, "invalid_request")
