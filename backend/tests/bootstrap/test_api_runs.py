import pytest
from fastapi.testclient import TestClient

from app.bootstrap.app_factory import create_app
from app.bootstrap.container import build_container
from app.domain.exceptions import PersistenceUnavailableError
from app.infrastructure.config.settings import Settings
from tests.bootstrap.test_api_endpoints import MARKER, assert_error
from tests.fakes.fake_model_execution import FakeModelExecution
from tests.fakes.in_memory_run_repository import InMemoryRunRepository


def make_client(repo=None, **settings):
    container = build_container(
        Settings(_env_file=None, **settings), FakeModelExecution(), run_repository=repo
    )
    container.load_model.execute()
    return TestClient(create_app(container), raise_server_exceptions=False), container


def generate(client, prompt="hello"):
    return client.post("/v1/generate", json={"prompt": prompt, "max_new_tokens": 3}).json()


def test_list_is_newest_first_with_totals_and_no_text():
    with make_client()[0] as client:
        ids = [generate(client, MARKER)["request_id"] for _ in range(3)]
        body = client.get("/v1/runs", params={"limit": 2}).json()
        assert [r["request_id"] for r in body["items"]] == ids[::-1][:2]
        assert (body["total"], body["limit"], body["offset"]) == (3, 2, 0)
        assert MARKER not in client.get("/v1/runs").text
        assert "fake output" not in client.get("/v1/runs").text
        item = body["items"][0]
        assert item["source"] == "live" and item["status"] == "completed"
        assert item["created_at"].endswith("Z")
        assert item["environment"]["python"]
        assert item["token_offsets_ns"] and item["config"]["max_new_tokens"] == 3


def test_status_filter_and_pagination_offset():
    with make_client()[0] as client:
        for _ in range(3):
            generate(client)
        assert client.get("/v1/runs", params={"status": "failed"}).json()["total"] == 0
        page = client.get("/v1/runs", params={"limit": 2, "offset": 2}).json()
        assert len(page["items"]) == 1


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"status": "bogus"}, {"limit": "x"}],
)
def test_bad_query_bounds_are_422_envelope(params):
    with make_client()[0] as client:
        assert_error(client.get("/v1/runs", params=params), 422, "invalid_request")


def test_get_and_delete_and_404():
    with make_client()[0] as client:
        rid = generate(client)["request_id"]
        assert client.get(f"/v1/runs/{rid}").json()["request_id"] == rid
        assert client.delete(f"/v1/runs/{rid}").status_code == 204
        assert_error(client.get(f"/v1/runs/{rid}"), 404, "run_not_found")
        assert_error(client.delete(f"/v1/runs/{rid}"), 404, "run_not_found")


def test_persistence_outage_is_503_for_history_but_not_for_inference():
    class Down(InMemoryRunRepository):
        def _fail(self, *a, **k):
            raise PersistenceUnavailableError("down")

        add = get = list = count = delete = _fail

    client, _ = make_client(Down())
    assert (
        client.post("/v1/generate", json={"prompt": "hi", "max_new_tokens": 2}).status_code == 200
    )
    assert_error(client.get("/v1/runs"), 503, "persistence_unavailable")


def test_unmigrated_database_does_not_break_inference_or_health():
    client, _ = make_client(db_auto_migrate=False)  # no lifespan migration, no tables
    assert (
        client.post("/v1/generate", json={"prompt": "hi", "max_new_tokens": 2}).status_code == 200
    )
    assert client.get("/health").status_code == 200
    assert_error(client.get("/v1/runs"), 503, "persistence_unavailable")
