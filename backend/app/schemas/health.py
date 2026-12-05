from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

ComponentState = Literal["ok", "degraded", "down", "mock"]
OverallState = Literal["ok", "degraded", "down"]


class ComponentHealth(BaseModel):
    name: str
    status: ComponentState
    message: str
    latency_ms: float | None = None
    details: dict[str, Any] = {}


class HealthReport(BaseModel):
    status: OverallState
    app: str
    version: str
    environment: str
    phase: int
    checked_at: str
    components: dict[str, ComponentHealth]
