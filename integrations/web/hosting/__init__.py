"""Adapter deploy situs statis. Adapter TIDAK memeriksa approval — itu tugas backend sebelum memanggilnya."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from integrations.publishing.base import PublishError, PublishResult

__all__ = ["DeployAdapter", "DeployRequest", "PublishError", "PublishResult"]


@dataclass(frozen=True)
class DeployRequest:
    bundle_path: Path
    bundle_sha256: str
    site_name: str
    #: ID situs di penyedia dari deploy sebelumnya ("" = buat situs baru)
    site_id: str
    idempotency_key: str


class DeployAdapter(Protocol):
    name: str
    mock: bool

    def deploy(self, request: DeployRequest) -> PublishResult: ...
