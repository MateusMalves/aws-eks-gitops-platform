"""Stage 4: pagination, uniform errors, metrics, idempotency, migrations."""

from __future__ import annotations

import threading

import fakeredis
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import make_session_factory
from app.main import create_app


def make_client(tmp_path):
    database_url = f"sqlite:///{tmp_path}/test.db"
    app = create_app(
        settings=Settings(database_url=database_url, redis_url="redis://localhost:6379/0"),
        session_factory=make_session_factory(database_url),
        cache=fakeredis.FakeRedis(),
    )
    return TestClient(app, raise_server_exceptions=False)


def test_pagination_limits_and_offset(tmp_path):
    with make_client(tmp_path) as client:
        for i in range(5):
            client.post("/items", json={"name": f"item-{i}"})
        page = client.get("/items", params={"limit": 2, "offset": 2}).json()
        assert [i["name"] for i in page["items"]] == ["item-2", "item-3"]
        assert page["total"] == 5 and page["limit"] == 2 and page["offset"] == 2
        assert client.get("/items", params={"limit": 0}).status_code == 422
        assert client.get("/items", params={"limit": 201}).status_code == 422
        assert client.get("/items", params={"offset": -1}).status_code == 422


def test_uniform_error_format_and_request_id(tmp_path):
    with make_client(tmp_path) as client:
        response = client.get("/items/999", headers={"x-request-id": "req-123"})
        assert response.status_code == 404
        body = response.json()
        assert body["error"]["code"] == "not_found"
        assert body["error"]["request_id"] == "req-123"
        assert response.headers["x-request-id"] == "req-123"
        validation = client.post("/items", json={"name": ""})
        assert validation.json()["error"]["code"] == "validation_error"


def test_metrics_endpoint(tmp_path):
    with make_client(tmp_path) as client:
        item_id = client.post("/items", json={"name": "widget"}).json()["id"]
        client.get(f"/items/{item_id}")  # miss
        client.get(f"/items/{item_id}")  # hit
        text = client.get("/metrics").text
        assert "http_requests_total" in text
        assert "http_request_duration_seconds" in text
        assert 'cache_requests_total{result="hit"} 1.0' in text
        assert 'cache_requests_total{result="miss"} 1.0' in text
        assert "db_pool_connections_checked_out" in text


def test_idempotency_replay_and_conflict(tmp_path):
    with make_client(tmp_path) as client:
        headers = {"Idempotency-Key": "key-1"}
        first = client.post("/items", json={"name": "widget"}, headers=headers)
        replay = client.post("/items", json={"name": "widget"}, headers=headers)
        assert first.status_code == replay.status_code == 201
        assert first.json()["id"] == replay.json()["id"]
        conflict = client.post("/items", json={"name": "other"}, headers=headers)
        assert conflict.status_code == 409
        assert client.get("/items").json()["total"] == 1


def test_idempotency_concurrent_same_key(tmp_path):
    with make_client(tmp_path) as client:
        results: list[int] = []

        def post():
            response = client.post(
                "/items", json={"name": "widget"}, headers={"Idempotency-Key": "race"}
            )
            results.append(response.json()["id"])

        threads = [threading.Thread(target=post) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(set(results)) == 1
        assert client.get("/items").json()["total"] == 1


def test_migration_cycle(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    database_url = f"sqlite:///{tmp_path}/migrated.db"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    tables = inspect(create_engine(database_url)).get_table_names()
    assert "items" in tables and "idempotency_keys" in tables
    command.downgrade(config, "base")
    tables = inspect(create_engine(database_url)).get_table_names()
    assert "items" not in tables
    command.upgrade(config, "head")
    assert "items" in inspect(create_engine(database_url)).get_table_names()


def test_tracing_disabled_without_endpoint(tmp_path):
    from app.tracing import setup_tracing

    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/x.db", redis_url="redis://localhost:6379/0"
    )
    assert setup_tracing(None, None, settings) is False
