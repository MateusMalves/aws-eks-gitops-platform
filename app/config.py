"""Runtime configuration, read from environment variables only.

No secret has a real default: DATABASE_URL and REDIS_URL fall back to local
development values so the service can boot on a laptop, and in Kubernetes
they are injected from a Secret (see k8s/base/deployment.yaml).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql+psycopg://app:app@localhost:5432/app")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "60"))
    environment: str = os.getenv("ENVIRONMENT", "local")


def get_settings() -> Settings:
    return Settings()
