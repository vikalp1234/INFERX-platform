import re

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.adapters.inbound.http.body_limit import BodyLimitMiddleware


def make():
    app = FastAPI()

    @app.post("/a/{item}/big")
    async def big(item: str, request: Request):
        return {"n": len(await request.body())}

    @app.post("/a/{item}/small")
    async def small(item: str, request: Request):
        return {"n": len(await request.body())}

    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=1024,
        pattern_overrides=[(re.compile(r"^/a/[0-9a-f]{8}/big$"), 4096)],
    )
    return TestClient(app, raise_server_exceptions=False)


def test_pattern_override_applies_to_matching_paths_only():
    client = make()
    assert client.post("/a/0123abcd/big", content=b"x" * 3000).status_code == 200
    assert client.post("/a/0123abcd/big", content=b"x" * 5000).status_code == 413
    assert client.post("/a/0123abcd/small", content=b"x" * 3000).status_code == 413
    assert client.post("/a/not-hex!/big", content=b"x" * 3000).status_code == 413
