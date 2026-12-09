"""Skema API Website + Growth & Startup Builder (Phase 9)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.schemas.content import ContentDetail, ContentSummary, FactIn


class ArticleIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    summary: str = Field(default="", max_length=300)
    facts: list[FactIn] = Field(default_factory=list, max_length=6)


class FeatureIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)


class ProjectIn(BaseModel):
    kind: Literal["website", "startup"]
    name: str = Field(min_length=3, max_length=80)
    tagline: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=300)
    topic: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=200)
    contact_email: str = Field(default="", max_length=254)
    articles: list[ArticleIn] = Field(default_factory=list, max_length=20)
    problem: str = Field(default="", max_length=400)
    solution: str = Field(default="", max_length=400)
    audience: str = Field(default="", max_length=160)
    differentiation: str = Field(default="", max_length=300)
    revenue_model: str = Field(default="", max_length=300)
    features: list[FeatureIn] = Field(default_factory=list, max_length=8)
    facts: list[FactIn] = Field(default_factory=list, max_length=12)
    platforms: list[str] = Field(default_factory=list, max_length=8)
    start: bool = True


class ProjectSummary(ContentSummary):
    site_url: str = ""


class ProjectDetail(ContentDetail):
    site_url: str = ""
    project: dict[str, Any]


class PreviewUrlOut(BaseModel):
    url: str
    expires_at: datetime


class DocumentOut(BaseModel):
    name: str
    title: str
    text: str


class SourceFileOut(BaseModel):
    path: str
    text: str


class ProjectToolsOut(BaseModel):
    site_builder: dict[str, Any]
    article_writer: dict[str, Any]
    startup_writer: dict[str, Any]
    mvp_generator: dict[str, Any]
    promo_writer: dict[str, Any]
    git: dict[str, Any]
    node: dict[str, Any]
    netlify: dict[str, Any]
    search: dict[str, Any]
    storage_bytes: int
    platforms: dict[str, str]


class TrafficReport(BaseModel):
    artifact_id: str
    site_url: str
    deploys: list[dict[str, Any]]
    posts: list[dict[str, Any]]
    analytics_connected: bool
    note: str
