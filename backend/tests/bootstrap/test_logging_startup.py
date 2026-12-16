import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_benchmark_repository import InMemoryBenchmarkRepository
from tests.fakes.in_memory_evaluation_repository import InMemoryEvaluationRepository
from tests.fakes.in_memory_experiment_repository import InMemoryExperimentRepository
from tests.fakes.in_memory_run_repository import InMemoryRunRepository


@pytest.fixture(autouse=True)
def _restore_root_logging():
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for h in list(root.handlers):
        if h not in handlers:
            root.removeHandler(h)
    root.setLevel(level)


def test_starting_the_server_configures_json_logs_so_the_access_line_is_emitted(capsys):
    container = build_container(
        Settings(_env_file=None, env="test"),
        FakeModelExecution(),
        run_repository=InMemoryRunRepository(),
        benchmark_repository=InMemoryBenchmarkRepository(),
        experiment_repository=InMemoryExperimentRepository(),
        evaluation_repository=InMemoryEvaluationRepository(),
    )
    with TestClient(create_app(container)) as client:
        client.get("/health", headers={"X-Request-ID": "startup-log-1"})
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    access = [x for x in lines if x["message"] == "http_request"]
    assert access and access[0]["route"] == "/health" and access[0]["request_id"] == "startup-log-1"
