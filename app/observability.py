"""Structured JSON logs, request IDs and Prometheus metrics."""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextvars import ContextVar

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


class Metrics:
    """Per-app registry so tests creating many apps never collide."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "http_requests_total",
            "HTTP requests",
            ["method", "path", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "http_request_duration_seconds",
            "HTTP request latency",
            ["method", "path"],
            registry=self.registry,
        )
        self.cache = Counter(
            "cache_requests_total",
            "Cache lookups by result",
            ["result"],
            registry=self.registry,
        )
        self.db_pool_checked_out = Gauge(
            "db_pool_connections_checked_out",
            "SQLAlchemy pool connections in use",
            registry=self.registry,
        )

    def render(self, engine=None) -> bytes:
        if engine is not None:
            pool = getattr(engine, "pool", None)
            checked_out = getattr(pool, "checkedout", None)
            if callable(checked_out):
                self.db_pool_checked_out.set(checked_out())
        return generate_latest(self.registry)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, metrics: Metrics):
        super().__init__(app)
        self.metrics = metrics
        self.logger = logging.getLogger("app.http")

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        finally:
            elapsed = time.perf_counter() - started
            route = request.scope.get("route")
            path = getattr(route, "path", request.url.path)
            self.metrics.requests.labels(request.method, path, str(status)).inc()
            self.metrics.latency.labels(request.method, path).observe(elapsed)
            self.logger.info("%s %s -> %s in %.1fms", request.method, path, status, elapsed * 1000)
            request_id_var.reset(token)
