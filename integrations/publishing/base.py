"""Kontrak adapter upload. Adapter TIDAK memeriksa approval — itu tugas backend sebelum memanggilnya."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class PublishRequest:
    platform: str
    video_path: Path
    thumbnail_path: Path | None
    metadata: dict[str, Any]
    idempotency_key: str
    visibility: str = "public"


@dataclass(frozen=True)
class PublishResult:
    external_id: str
    url: str
    mock: bool
    detail: dict[str, Any] = field(default_factory=dict)


class PublishError(Exception):
    """`permanent=True` → tidak di-retry (mis. kredensial dicabut, video ditolak platform)."""

    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


class Adapter(Protocol):
    name: str
    mock: bool

    def publish(self, request: PublishRequest) -> PublishResult: ...
