"""Runtime configuration, read from environment variables only.

No secret has a real default: DATABASE_URL and REDIS_URL fall back to local
development values so the service can boot on a laptop, and in Kubernetes
they are injected from a Secret (see k8s/base/deployment.yaml).

Configuration is validated eagerly at construction: an unparseable URL, a
non-positive cache TTL or an unknown environment fails startup with a clear
message instead of surfacing later as a connection error.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

_DATABASE_SCHEMES = {"postgresql", "postgresql+psycopg", "sqlite"}
_REDIS_SCHEMES = {"redis", "rediss"}
_ENVIRONMENTS = {"local", "test", "staging", "prod", "production"}


def _validate_url(name: str, value: str, schemes: set[str]) -> None:
    if not value or not value.strip():
        raise ValueError(f"{name} is required and must not be empty")
    parsed = urlparse(value)
    if parsed.scheme not in schemes:
        raise ValueError(f"{name} must use one of {sorted(schemes)} schemes, got {parsed.scheme!r}")
    if parsed.scheme != "sqlite" and not parsed.hostname:
        raise ValueError(f"{name} must include a host")


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql+psycopg://app:app@localhost:5432/app"
        )
    )
    redis_url: str = field(
        default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0")
    )
    cache_ttl_seconds: int = field(
        default_factory=lambda: int(os.getenv("CACHE_TTL_SECONDS", "60"))
    )
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "local"))
    # OpenTelemetry: tracing is a no-op unless an OTLP endpoint is configured.
    otel_exporter_otlp_endpoint: str = field(
        default_factory=lambda: os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    )
    otel_service_name: str = field(
        default_factory=lambda: os.getenv("OTEL_SERVICE_NAME", "eks-gitops-platform-api")
    )

    def __post_init__(self) -> None:
        _validate_url("DATABASE_URL", self.database_url, _DATABASE_SCHEMES)
        _validate_url("REDIS_URL", self.redis_url, _REDIS_SCHEMES)
        if not isinstance(self.cache_ttl_seconds, int) or self.cache_ttl_seconds <= 0:
            raise ValueError("CACHE_TTL_SECONDS must be a positive integer")
        if self.environment not in _ENVIRONMENTS:
            raise ValueError(
                f"ENVIRONMENT must be one of {sorted(_ENVIRONMENTS)}, got {self.environment!r}"
            )
        if self.otel_exporter_otlp_endpoint:
            _validate_url(
                "OTEL_EXPORTER_OTLP_ENDPOINT",
                self.otel_exporter_otlp_endpoint,
                {"http", "https"},
            )


def get_settings() -> Settings:
    return Settings()
