"""The no-prompt-text rule holds on PostgreSQL too: every row of every table is scanned."""

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.infrastructure.config.settings import Settings
from app.infrastructure.database.engine import build_engine
from tests.bootstrap.test_api_benchmark_jobs import poll as poll_benchmark
from tests.bootstrap.test_api_benchmark_jobs import start
from tests.bootstrap.test_api_evaluations import jsonl
from tests.bootstrap.test_api_evaluations import poll as poll_evaluation
from tests.database import database_url, requires_postgres
from tests.fakes.fake_model_execution import FakeModelExecution

MARKER = "PG-PRIVATE-MARKER-9e41"
PROV = {"name": "mine", "source": "unit test", "licence": "test-only"}


@requires_postgres
def test_marker_text_is_absent_from_every_table_after_real_runs(tmp_path):
    url = database_url(tmp_path)
    container = build_container(Settings(_env_file=None, database_url=url), FakeModelExecution())
    container.load_model.execute()
    with TestClient(create_app(container)) as client:
        client.post("/v1/generate", json={"prompt": f"{MARKER} generate", "max_new_tokens": 3})
        job = start(client, prompt=f"{MARKER} bench", label="marker-label").json()["job_id"]
        poll_benchmark(client, job, {"completed"})
        evaluation = client.post(
            "/v1/evaluations/jobs",
            json={
                "dataset": jsonl((f"{MARKER} question", f"{MARKER} answer")),
                "provenance": PROV,
                "evaluator": "contains",
                "max_new_tokens": 3,
                "label": "marker-label",
            },
        ).json()["job_id"]
        poll_evaluation(client, evaluation, {"completed"})
    engine = build_engine(url)
    try:
        dump, rows = [], 0
        with engine.connect() as conn:
            for table in inspect(engine).get_table_names():
                found = conn.execute(text(f'SELECT * FROM "{table}"')).fetchall()  # noqa: S608
                rows += len(found)
                dump.append(repr(found))
    finally:
        engine.dispose()
    assert rows >= 4  # the scan is not vacuous: runs, a benchmark, a job and an evaluation
    assert MARKER not in "".join(dump)
