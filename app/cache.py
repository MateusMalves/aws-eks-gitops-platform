"""Cache-aside helpers over Redis.

The client is injected so tests can pass fakeredis and production passes a
real redis-py client pointed at ElastiCache. Cache failures must never take
the API down: reads fall back to the database, writes are best-effort.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class CacheClient(Protocol):
    def get(self, key: str) -> bytes | str | None: ...
    def setex(self, key: str, ttl: int, value: str) -> Any: ...
    def delete(self, key: str) -> Any: ...
    def ping(self) -> bool: ...


def item_key(item_id: int) -> str:
    return f"item:{item_id}"


def get_cached_item(cache: CacheClient, item_id: int) -> dict[str, Any] | None:
    try:
        raw = cache.get(item_key(item_id))
    except Exception:  # cache is an optimization, not a dependency
        logger.warning("cache get failed", exc_info=True)
        return None
    if raw is None:
        return None
    return json.loads(raw)


def cache_item(cache: CacheClient, item: dict[str, Any], ttl_seconds: int) -> None:
    try:
        cache.setex(item_key(item["id"]), ttl_seconds, json.dumps(item))
    except Exception:
        logger.warning("cache set failed", exc_info=True)


def invalidate_item(cache: CacheClient, item_id: int) -> None:
    try:
        cache.delete(item_key(item_id))
    except Exception:
        logger.warning("cache delete failed", exc_info=True)
