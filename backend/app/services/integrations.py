"""Integrations & Tools (Phase 10, MASTER_PROMPT §7 butir 13): registry tool, status koneksi, izin per misi.

Hanya MELAPORKAN keadaan nyata — tidak ada tombol "hubungkan" palsu. Koneksi diatur di tempat aslinya:
akun platform di Publishing Center, provider AI di `.env` backend, tool AI Employee di Employee Center.
Status MOCK selalu dilabeli MOCK.
"""

from __future__ import annotations

import shutil
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.tools.catalog import TOOL_CATALOG
from backend.app.core.config import Settings
from backend.app.models import AiEmployee, Mission
from backend.app.services import publishing
from backend.app.services.llm import ai_status
from brain_engine.versioning.git_vault import git_available
from integrations.llm.registry import provider_status, tts_status
from integrations.media.ffmpeg import find_tools

STATE_MAP = {
    "MOCK": "mock",
    "LOCAL": "local",
    "CONFIGURED": "configured",
    "NOT_CONFIGURED": "not_configured",
    "NOT_IMPLEMENTED": "not_implemented",
}
AI_KINDS = {
    "ai": ("LLM (teks)", "AI_PROVIDER"),
    "embedding": ("Embedding (Brain search)", "EMBEDDING_PROVIDER"),
    "search": ("Pencarian web", "SEARCH_PROVIDER"),
    "tts": ("Text-to-speech", "TTS_PROVIDER"),
    "image": ("Generate gambar", "IMAGE_PROVIDER"),
    "video": ("Generate video", "VIDEO_PROVIDER"),
}


def _entry(
    key: str, category: str, name: str, state: str, detail: str, configure: str, link: str | None = None
) -> dict[str, Any]:
    return {
        "key": key,
        "category": category,
        "name": name,
        "state": state,
        "mock": state == "mock",
        "detail": detail,
        "configure": configure,
        "link": link,
    }


def connections(db: Session, settings: Settings) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for kind, (label, env) in AI_KINDS.items():
        status = (
            tts_status(
                settings.tts_provider,
                voice=settings.tts_voice,
                piper_model=settings.tts_piper_model,
                piper_path=settings.tts_piper_path,
            )
            if kind == "tts"
            else ai_status(settings, settings.ai_provider)
            if kind == "ai"
            else provider_status(kind, getattr(settings, f"{kind}_provider"))
        )
        out.append(
            _entry(
                f"ai.{kind}",
                "ai",
                f"{label}: {status.provider or '—'}",
                STATE_MAP[status.state],
                status.detail,
                f"{env} di .env backend",
                "/settings",
            )
        )

    for row in publishing.ensure_channels(db):
        view = publishing.channel_view(settings, row)
        if row.adapter == "mock":
            state, detail = "mock", "Adapter MOCK: upload disimulasikan, tidak terkirim ke platform."
        elif view["connected"]:
            state, detail = "connected", f"Terhubung lewat API resmi ({row.adapter}); mode {row.mode}."
        elif row.mode == "manual":
            state, detail = "manual", "Mode manual: Manager mengunggah sendiri dengan paket yang disiapkan."
        else:
            state, detail = "not_configured", "Belum terhubung."
        out.append(
            _entry(
                f"publishing.{row.platform}",
                "publishing",
                view["label"],
                state,
                detail,
                "Publishing Center → Kanal",
                "/publishing",
            )
        )

    netlify = bool(settings.netlify_auth_token.get_secret_value())
    out.append(
        _entry(
            "deploy.netlify",
            "publishing",
            "Deploy website: Netlify",
            "configured" if netlify else "not_configured",
            "Token tersedia di backend (deploy tetap butuh approval Manager)."
            if netlify
            else "NETLIFY_AUTH_TOKEN kosong: deploy memakai adapter MOCK.",
            "NETLIFY_AUTH_TOKEN di .env backend",
            "/studio",
        )
    )

    tools = find_tools(settings.ffmpeg_path)
    out.append(
        _entry(
            "system.ffmpeg",
            "system",
            "FFmpeg (render video)",
            "available" if tools else "missing",
            str(tools.ffmpeg) if tools else "Tidak ditemukan: render video nonaktif.",
            "FFMPEG_PATH atau PATH sistem",
        )
    )
    out.append(
        _entry(
            "system.git",
            "system",
            "Git (versi vault Brain)",
            "available" if git_available() else "missing",
            "Riwayat versi catatan Brain aktif." if git_available() else "Riwayat versi Brain nonaktif.",
            "Pasang Git",
        )
    )
    pg = shutil.which("pg_dump")
    docker = shutil.which("docker")
    out.append(
        _entry(
            "system.pg_dump",
            "system",
            "pg_dump (backup database)",
            "available" if pg or docker else "missing",
            f"pg_dump lokal: {pg}"
            if pg
            else (
                f"Lewat Docker ({settings.backup_pg_docker_container})"
                if docker
                else "Backup database tidak bisa jalan."
            ),
            "PostgreSQL client tools atau BACKUP_PG_DOCKER_CONTAINER",
            "/monitoring",
        )
    )
    vault = settings.brain_path
    out.append(
        _entry(
            "system.obsidian",
            "system",
            "Vault Obsidian (Brain)",
            "available" if vault.exists() else "missing",
            str(vault),
            "BRAIN_VAULT_PATH",
            "/brain",
        )
    )
    return out


def tools_registry(db: Session, mission_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """Katalog tool + pemegangnya. Memasang tool bukan izin: tiap pemanggilan lewat Policy Engine."""
    q = select(AiEmployee).where(AiEmployee.status != "disabled")
    if mission_id is not None:
        q = q.where((AiEmployee.mission_id == mission_id) | AiEmployee.executive_role.is_not(None))
    employees = list(db.scalars(q))
    missions = {m.id: m.name for m in db.scalars(select(Mission))}
    out = []
    for key, info in TOOL_CATALOG.items():
        holders = [e for e in employees if key in (e.tools or [])]
        out.append(
            {
                **info,
                "employees": len(holders),
                "holders": [
                    {
                        "id": str(e.id),
                        "name": e.name,
                        "title": e.title,
                        "mission": missions.get(e.mission_id, "Eksekutif") if e.mission_id else "Eksekutif",
                    }
                    for e in holders[:50]
                ],
                "missions": sorted({missions.get(e.mission_id, "") for e in holders if e.mission_id}),
            }
        )
    return out
