"""Small FastAPI service used to demonstrate the platform.

Endpoints:
  GET  /healthz      liveness  - process is up, no dependency checks
  GET  /readyz       readiness - database reachable (cache is degradable)
  GET  /metrics      Prometheus metrics
  POST /items        create an item (PostgreSQL, optional Idempotency-Key)
  GET  /items        list items, paginated (?limit=&offset=)
  GET  /items/{id}   read one item, cache-aside via Redis

Kubernetes uses /healthz for the liveness probe and /readyz for the
readiness probe. Readiness requires PostgreSQL only: Redis is a cache
optimization with database fallback, so a Redis outage degrades reads but
must not remove pods from the Service endpoints. An RDS outage does.

Schema is managed by Alembic (`alembic upgrade head`, run by the container
entrypoint); the app itself never creates tables outside tests.
"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import asynccontextmanager
from typing import Annotated, Any

import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.cache import CacheClient, cache_item, get_cached_item
from app.config import Settings, get_settings
from app.db import IdempotencyKey, Item, make_session_factory
from app.observability import Metrics, ObservabilityMiddleware, configure_logging, request_id_var
from app.tracing import setup_tracing

logger = logging.getLogger(__name__)


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class ItemOut(BaseModel):
    id: int
    name: str
    description: str


class ItemPage(BaseModel):
    items: list[ItemOut]
    total: int
    limit: int
    offset: int


def get_db(request: Request):
    with request.app.state.session_factory() as session:
        yield session


def get_cache(request: Request) -> CacheClient:
    return request.app.state.cache


DbSession = Annotated[Session, Depends(get_db)]
Cache = Annotated[CacheClient, Depends(get_cache)]


def _to_dict(item: Item) -> dict[str, Any]:
    return {"id": item.id, "name": item.name, "description": item.description}


def _error(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": code, "message": message, "request_id": request_id_var.get()}
    }
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body)


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    cache: CacheClient | None = None,
) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    factory = session_factory or make_session_factory(settings.database_url, create_tables=False)
    engine = factory.kw["bind"]
    metrics = Metrics()
    cache_client = cache or redis.Redis.from_url(
        settings.redis_url, socket_connect_timeout=2, socket_timeout=2
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Explicit resource lifecycle: connections are closed on shutdown,
        # not left to process teardown.
        yield
        try:
            cache_client.close()
        except Exception:
            logger.warning("error closing Redis client", exc_info=True)
        engine.dispose()

    app = FastAPI(title="eks-gitops-platform demo API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.cache = cache_client
    app.state.metrics = metrics
    app.add_middleware(ObservabilityMiddleware, metrics=metrics)
    setup_tracing(app, engine, settings)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            return _error(
                exc.status_code,
                detail.get("status", "http_error"),
                detail.get("status", "error"),
                details=detail,
            )
        code = {404: "not_found", 409: "conflict"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(detail))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return _error(422, "validation_error", "request validation failed", details=exc.errors())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return _error(500, "internal_error", "internal server error")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(db: DbSession, cache: Cache):
        # PostgreSQL is a hard dependency; Redis is degradable (cache-aside
        # falls back to the database), so only the database gates readiness.
        checks: dict[str, str] = {}
        try:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            logger.warning("readiness: database check failed", exc_info=True)
            checks["database"] = "error"
        try:
            cache.ping()
            checks["cache"] = "ok"
        except Exception:
            logger.warning("readiness: cache check failed (degraded)", exc_info=True)
            checks["cache"] = "error"
        if checks["database"] == "error":
            raise HTTPException(status_code=503, detail={"status": "not_ready", **checks})
        status = "ready" if checks["cache"] == "ok" else "degraded"
        return {"status": status, **checks}

    @app.get("/metrics")
    def metrics_endpoint():
        return PlainTextResponse(metrics.render(engine), media_type="text/plain; version=0.0.4")

    @app.post("/items", status_code=201, response_model=ItemOut)
    def create_item(
        payload: ItemCreate,
        db: DbSession,
        idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
    ):
        fingerprint = hashlib.sha256(
            json.dumps(payload.model_dump(), sort_keys=True).encode()
        ).hexdigest()
        if idempotency_key:
            existing = db.get(IdempotencyKey, idempotency_key)
            if existing is not None:
                if existing.fingerprint != fingerprint:
                    raise HTTPException(
                        status_code=409,
                        detail="idempotency key already used with a different payload",
                    )
                return _to_dict(db.get(Item, existing.item_id))
        item = Item(name=payload.name, description=payload.description)
        db.add(item)
        try:
            db.flush()
            if idempotency_key:
                db.add(
                    IdempotencyKey(key=idempotency_key, fingerprint=fingerprint, item_id=item.id)
                )
            db.commit()
        except IntegrityError:
            db.rollback()
            if idempotency_key:
                # Concurrent request with the same key won the race: replay it.
                winner = db.get(IdempotencyKey, idempotency_key)
                if winner is not None:
                    if winner.fingerprint != fingerprint:
                        raise HTTPException(
                            status_code=409,
                            detail="idempotency key already used with a different payload",
                        ) from None
                    return _to_dict(db.get(Item, winner.item_id))
            raise HTTPException(status_code=409, detail="item name already exists") from None
        db.refresh(item)
        return _to_dict(item)

    @app.get("/items", response_model=ItemPage)
    def list_items(
        db: DbSession,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        total = db.scalar(select(func.count()).select_from(Item)) or 0
        items = db.scalars(select(Item).order_by(Item.id).limit(limit).offset(offset)).all()
        return {
            "items": [_to_dict(i) for i in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/items/{item_id}", response_model=ItemOut)
    def get_item(item_id: int, db: DbSession, cache: Cache):
        cached = get_cached_item(cache, item_id)
        if cached is not None:
            metrics.cache.labels("hit").inc()
            return cached
        metrics.cache.labels("miss").inc()
        item = db.get(Item, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="item not found")
        data = _to_dict(item)
        cache_item(cache, data, settings.cache_ttl_seconds)
        return data

    return app


app = create_app()
