"""API tests: SQLite database + fakeredis, no external services."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.cache import item_key
from app.config import Settings
from app.db import make_session_factory
from app.main import create_app


@pytest.fixture()
def cache():
    return fakeredis.FakeRedis()


@pytest.fixture()
def client(cache, tmp_path):
    database_url = f"sqlite:///{tmp_path}/test.db"
    settings = Settings(database_url=database_url, redis_url="redis://unused/0")
    app = create_app(
        settings=settings,
        session_factory=make_session_factory(database_url),
        cache=cache,
    )
    with TestClient(app) as test_client:
        yield test_client


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_ok(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"
    assert response.json()["cache"] == "ok"


def test_readyz_degraded_when_cache_down(cache, tmp_path):
    class BrokenCache:
        def ping(self):
            raise ConnectionError("down")

        def get(self, key):
            raise ConnectionError("down")

        def setex(self, key, ttl, value):
            raise ConnectionError("down")

        def delete(self, key):
            raise ConnectionError("down")

    database_url = f"sqlite:///{tmp_path}/test.db"
    app = create_app(
        settings=Settings(database_url=database_url, redis_url="redis://unused/0"),
        session_factory=make_session_factory(database_url),
        cache=BrokenCache(),
    )
    with TestClient(app) as test_client:
        assert test_client.get("/healthz").status_code == 200  # liveness unaffected
        # Redis is degradable: readiness stays 200, reported as degraded.
        response = test_client.get("/readyz")
        assert response.status_code == 200
        assert response.json() == {"status": "degraded", "database": "ok", "cache": "error"}


def test_create_and_list_items(client):
    created = client.post("/items", json={"name": "widget", "description": "demo"})
    assert created.status_code == 201
    assert created.json()["name"] == "widget"

    listed = client.get("/items")
    assert listed.status_code == 200
    assert [item["name"] for item in listed.json()["items"]] == ["widget"]
    assert listed.json()["total"] == 1


def test_duplicate_name_conflict(client):
    assert client.post("/items", json={"name": "widget"}).status_code == 201
    assert client.post("/items", json={"name": "widget"}).status_code == 409


def test_get_item_cache_aside(client, cache):
    item_id = client.post("/items", json={"name": "cached"}).json()["id"]
    assert cache.get(item_key(item_id)) is None

    first = client.get(f"/items/{item_id}")
    assert first.status_code == 200
    assert cache.get(item_key(item_id)) is not None  # populated on first read

    second = client.get(f"/items/{item_id}")
    assert second.json() == first.json()


def test_get_missing_item_404(client):
    assert client.get("/items/999").status_code == 404


def test_validation_rejects_empty_name(client):
    assert client.post("/items", json={"name": ""}).status_code == 422
