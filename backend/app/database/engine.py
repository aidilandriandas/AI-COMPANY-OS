"""Koneksi PostgreSQL (SQLAlchemy 2, driver psycopg 3)."""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine

from backend.app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=settings.health_check_timeout_seconds,
        connect_args={"connect_timeout": max(1, int(settings.health_check_timeout_seconds))},
    )
