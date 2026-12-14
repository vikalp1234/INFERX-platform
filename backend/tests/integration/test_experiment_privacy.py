"""The experiment tables and the database files never contain prompt text (real SQLite)."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.domain.experiments.experiment import SWEEP_FILLER
from app.infrastructure.config.settings import Settings
from tests.fakes.fake_model_execution import FakeModelExecution

MARKER = "SECRET-PROMPT-MARKER-DB"


def wait(client, run_id):
    for _ in range(400):
        run = client.get(f"/v1/experiment-runs/{run_id}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.01)
    raise AssertionError("run did not finish")


def test_database_files_hold_the_sweep_recipe_but_no_repeat_prompt_text(tmp_path):
    db = tmp_path / "privacy.db"
    settings = Settings(_env_file=None, database_url=f"sqlite:///{db}")
    container = build_container(settings, FakeModelExecution())
    container.load_model.execute()
    prompt = f"{MARKER} hello world"
    with TestClient(create_app(container)) as client:
        repeat = client.post(
            "/v1/experiments",
            json={"name": "r", "question": "q?", "kind": "repeat", "prompt": prompt,
                  "warmup_runs": 0, "measured_runs": 3, "max_new_tokens": 3},
        ).json()  # fmt: skip
        run = client.post(
            f"/v1/experiments/{repeat['experiment_id']}/runs", json={"prompt": prompt}
        )
        assert wait(client, run.json()["run_id"])["status"] == "completed"
        client.post(
            f"/v1/experiments/{repeat['experiment_id']}/runs", json={"prompt": f"{MARKER} wrong"}
        )
        sweep = client.post(
            "/v1/experiments",
            json={"name": "s", "question": "q?", "kind": "context_sweep",
                  "sweep_targets": [16], "warmup_runs": 0, "measured_runs": 3},
        ).json()  # fmt: skip
        run = client.post(f"/v1/experiments/{sweep['experiment_id']}/runs", json={})
        assert wait(client, run.json()["run_id"])["status"] == "completed"
        client.get(f"/v1/experiments/{repeat['experiment_id']}/report", params={"format": "html"})
    blob = b"".join(p.read_bytes() for p in Path(tmp_path).glob("privacy.db*"))
    assert MARKER.encode() not in blob
    assert SWEEP_FILLER.encode() in blob  # the recipe, not a stored prompt
