"""Failure and degradation behaviour: Redis/PG outages, corrupted cache,
commit failure, invalid configuration, unexpected errors."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cache import item_key
from app.config import Settings
from app.db import make_session_factory
from app.main import create_app


class BrokenCache:
    def ping(self):
        raise ConnectionError("redis down")

    def get(self, key):
        raise ConnectionError("redis down")

    def setex(self, key, ttl, value):
        raise ConnectionError("redis down")

    def delete(self, key):
        raise ConnectionError("redis down")


def make_client(tmp_path, cache):
    database_url = f"sqlite:///{tmp_path}/test.db"
    app = create_app(
        settings=Settings(database_url=database_url, redis_url="redis://localhost:6379/0"),
        session_factory=make_session_factory(database_url),
        cache=cache,
    )
    return TestClient(app, raise_server_exceptions=False)


def test_redis_down_reads_and_writes_fall_back_to_database(tmp_path):
    with make_client(tmp_path, BrokenCache()) as client:
        created = client.post("/items", json={"name": "widget"})
        assert created.status_code == 201
        item_id = created.json()["id"]
        # Read path: cache get fails, cache set fails, DB answer still served.
        response = client.get(f"/items/{item_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "widget"


def test_corrupted_cache_json_is_invalidated_and_db_serves(tmp_path):
    cache = fakeredis.FakeRedis()
    with make_client(tmp_path, cache) as client:
        item_id = client.post("/items", json={"name": "widget"}).json()["id"]
        cache.set(item_key(item_id), b"{not valid json")
        response = client.get(f"/items/{item_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "widget"
        # The corrupted entry was invalidated and repopulated with valid JSON.
        import json

        assert json.loads(cache.get(item_key(item_id)))["name"] == "widget"


def test_unexpected_cache_payload_is_invalidated(tmp_path):
    cache = fakeredis.FakeRedis()
    with make_client(tmp_path, cache) as client:
        item_id = client.post("/items", json={"name": "widget"}).json()["id"]
        cache.set(item_key(item_id), b'{"id": 99999, "name": "wrong"}')
        response = client.get(f"/items/{item_id}")
        assert response.status_code == 200
        assert response.json()["id"] == item_id


def test_readyz_503_when_database_down(tmp_path):
    database_url = "postgresql+psycopg://app:app@127.0.0.1:1/app"
    app = create_app(
        settings=Settings(database_url=database_url, redis_url="redis://localhost:6379/0"),
        session_factory=make_session_factory(database_url, create_tables=False),
        cache=fakeredis.FakeRedis(),
    )
    # No lifespan: create_all would also fail; readiness must report 503.
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["error"]["details"]["database"] == "error"
    assert client.get("/healthz").status_code == 200


def test_commit_failure_rolls_back_and_returns_500(tmp_path, monkeypatch):
    with make_client(tmp_path, fakeredis.FakeRedis()) as client:
        original_commit = Session.commit
        calls = {"count": 0}

        def failing_commit(self):
            calls["count"] += 1
            raise RuntimeError("commit exploded")

        monkeypatch.setattr(Session, "commit", failing_commit)
        response = client.post("/items", json={"name": "widget"})
        assert response.status_code == 500
        assert response.json()["error"]["message"] == "internal server error"
        monkeypatch.setattr(Session, "commit", original_commit)
        # Nothing was persisted by the failed transaction.
        assert client.get("/items").json()["items"] == []
        assert client.post("/items", json={"name": "widget"}).status_code == 201


@pytest.mark.parametrize(
    "kwargs",
    [
        {"database_url": ""},
        {"database_url": "mysql://localhost/db"},
        {"database_url": "postgresql+psycopg:///nohost"},
        {"redis_url": "http://localhost:6379"},
        {"redis_url": ""},
        {"cache_ttl_seconds": 0},
        {"cache_ttl_seconds": -5},
        {"environment": "banana"},
    ],
)
def test_invalid_configuration_fails_fast(kwargs):
    base = {"database_url": "sqlite:///tmp/x.db", "redis_url": "redis://localhost:6379/0"}
    with pytest.raises(ValueError):
        Settings(**{**base, **kwargs})


def test_valid_configuration_accepted():
    settings = Settings(
        database_url="postgresql+psycopg://app:app@db:5432/app",
        redis_url="rediss://cache:6379/0",
        cache_ttl_seconds=30,
        environment="prod",
    )
    assert settings.cache_ttl_seconds == 30
