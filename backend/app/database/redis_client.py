"""Koneksi Redis."""

from __future__ import annotations

from functools import lru_cache

import redis

from backend.app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    settings = get_settings()
    timeout = settings.health_check_timeout_seconds
    return redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=timeout,
        socket_timeout=timeout,
        decode_responses=True,
    )
