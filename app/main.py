"""Small FastAPI service used to demonstrate the platform.

Endpoints:
  GET  /healthz      liveness  - process is up, no dependency checks
  GET  /readyz       readiness - database and cache reachable
  POST /items        create an item (PostgreSQL)
  GET  /items        list items (PostgreSQL)
  GET  /items/{id}   read one item, cache-aside via Redis

Kubernetes uses /healthz for the liveness probe and /readyz for the
readiness probe, so a Redis/RDS outage removes pods from the Service
endpoints without restart-looping them.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, Any

import redis
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.cache import CacheClient, cache_item, get_cached_item
from app.config import Settings, get_settings
from app.db import Base, Item, make_session_factory


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class ItemOut(BaseModel):
    id: int
    name: str
    description: str


def get_db(request: Request):
    with request.app.state.session_factory() as session:
        yield session


def get_cache(request: Request) -> CacheClient:
    return request.app.state.cache


DbSession = Annotated[Session, Depends(get_db)]
Cache = Annotated[CacheClient, Depends(get_cache)]


def _to_dict(item: Item) -> dict[str, Any]:
    return {"id": item.id, "name": item.name, "description": item.description}


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    cache: CacheClient | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    # Tables are created on startup (lifespan), not at import time, so
    # importing this module never requires a reachable database.
    factory = session_factory or make_session_factory(settings.database_url, create_tables=False)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        Base.metadata.create_all(factory.kw["bind"])
        yield

    app = FastAPI(title="eks-gitops-platform demo API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.cache = cache or redis.Redis.from_url(
        settings.redis_url, socket_connect_timeout=2, socket_timeout=2
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(db: DbSession, cache: Cache):
        checks: dict[str, str] = {}
        try:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "error"
        try:
            cache.ping()
            checks["cache"] = "ok"
        except Exception:
            checks["cache"] = "error"
        if "error" in checks.values():
            raise HTTPException(status_code=503, detail={"status": "not_ready", **checks})
        return {"status": "ready", **checks}

    @app.post("/items", status_code=201, response_model=ItemOut)
    def create_item(payload: ItemCreate, db: DbSession):
        item = Item(name=payload.name, description=payload.description)
        db.add(item)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="item name already exists") from None
        db.refresh(item)
        return _to_dict(item)

    @app.get("/items", response_model=list[ItemOut])
    def list_items(db: DbSession):
        items = db.scalars(select(Item).order_by(Item.id)).all()
        return [_to_dict(item) for item in items]

    @app.get("/items/{item_id}", response_model=ItemOut)
    def get_item(
        item_id: int,
        db: DbSession,
        cache: Cache,
    ):
        cached = get_cached_item(cache, item_id)
        if cached is not None:
            return cached
        item = db.get(Item, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="item not found")
        data = _to_dict(item)
        cache_item(cache, data, settings.cache_ttl_seconds)
        return data

    return app


app = create_app()
