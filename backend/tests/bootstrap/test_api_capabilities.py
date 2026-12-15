import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import MARKER, assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository
from tests.fakes.in_memory_run_repository import InMemoryRunRepository
from tests.fakes.reduced_model_execution import ReducedModelExecution

PROMPT = f"{MARKER} hello world"


def make(execution):
    runs, benchmarks = InMemoryRunRepository(), InMemoryBenchmarkRepository()
    container = build_container(
        Settings(_env_file=None),
        execution,
        run_repository=runs,
        benchmark_repository=benchmarks,
        experiment_repository=InMemoryExperimentRepository(),
    )
    container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), runs, benchmarks


def body(**over):
    return {"prompt": PROMPT, "max_new_tokens": 3, **over}


def test_generate_with_unsupported_top_k_is_422_and_stores_nothing():
    client, runs, _ = make(ReducedModelExecution())
    response = client.post("/v1/generate", json=body(temperature=0.5, top_k=5))
    assert_error(response, 422, "unsupported_capability")
    message = response.json()["error"]["message"]
    assert message == "this engine does not support: top_k"
    assert MARKER not in response.text
    assert runs.count(None) == 0


def test_stream_and_benchmark_reject_unsupported_controls_too():
    client, runs, benchmarks = make(ReducedModelExecution())
    stream = client.post("/v1/generate/stream", json=body(temperature=0.5, seed=0))
    assert_error(stream, 422, "unsupported_capability")
    bench = client.post(
        "/v1/benchmarks",
        json=body(warmup_runs=0, measured_runs=1, repetition_penalty=1.3),
    )
    assert_error(bench, 422, "unsupported_capability")
    assert runs.count(None) == 0 and benchmarks.count() == 0


def test_supported_controls_succeed_on_the_reduced_engine():
    client, *_ = make(ReducedModelExecution())
    ok = client.post("/v1/generate", json=body(temperature=0.5, top_p=0.9, repetition_penalty=1.0))
    assert ok.status_code == 200, ok.text


def test_full_capability_engine_accepts_every_control():
    client, *_ = make(FakeModelExecution())
    ok = client.post(
        "/v1/generate",
        json=body(temperature=0.5, top_k=5, top_p=0.9, repetition_penalty=1.2, seed=0),
    )
    assert ok.status_code == 200, ok.text


FLAG_ORDER = [
    "streaming", "cancellation", "seed", "top_k", "top_p",
    "repetition_penalty", "token_timings", "kv_cache_estimate", "batching", "quantization",
]  # fmt: skip


def test_model_status_reports_the_engine_and_all_ten_flags():
    client, *_ = make(ReducedModelExecution())
    engine = client.get("/v1/model").json()["engine"]
    assert (engine["name"], engine["version"]) == ("reduced", "0")
    assert list(engine["capabilities"]) == FLAG_ORDER
    assert [k for k, v in engine["capabilities"].items() if v] == [
        "streaming", "top_p", "token_timings", "kv_cache_estimate",
    ]  # fmt: skip
    full = make(FakeModelExecution())[0].get("/v1/model").json()["engine"]
    assert (full["name"], full["capabilities"]["seed"]) == ("fake", True)


def test_a_stored_benchmark_carries_the_engine_in_its_environment():
    client, _, benchmarks = make(FakeModelExecution())
    response = client.post("/v1/benchmarks", json=body(warmup_runs=0, measured_runs=1))
    assert response.status_code == 200, response.text
    env = response.json()["environment"]
    assert (env["engine"], env["engine_version"]) == ("fake", "0")


@pytest.mark.parametrize("name", ["", "vllm", "Transformers"])
def test_unknown_engine_fails_at_build_with_the_registered_names(name):
    with pytest.raises(ValueError) as info:
        build_container(Settings(_env_file=None, engine=name))
    assert str(info.value) == f"unknown engine {name!r}; registered: transformers"


def test_an_injected_execution_wins_over_the_engine_setting():
    container = build_container(
        Settings(_env_file=None, engine="vllm"),
        FakeModelExecution(),
        run_repository=InMemoryRunRepository(),
        benchmark_repository=InMemoryBenchmarkRepository(),
        experiment_repository=InMemoryExperimentRepository(),
    )
    assert container.execution.capabilities().engine == "fake"
