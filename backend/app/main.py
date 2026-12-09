"""Entry point FastAPI.

Jalankan dari root repository:
    uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from backend.app.api.admin_routes import router as admin_router
from backend.app.api.analytics_routes import router as analytics_router
from backend.app.api.auth_routes import router as auth_router
from backend.app.api.brain_routes import router as brain_router
from backend.app.api.company_routes import router as company_router
from backend.app.api.content_routes import router as content_router
from backend.app.api.finance_routes import router as finance_router
from backend.app.api.mission_routes import router as mission_router
from backend.app.api.office_routes import router as office_router
from backend.app.api.orchestration_routes import router as orchestration_router
from backend.app.api.project_routes import router as project_router
from backend.app.api.publishing_routes import router as publishing_router
from backend.app.api.routes import router
from backend.app.api.system_routes import router as system_router
from backend.app.core.config import APP_VERSION, Settings, get_settings
from backend.app.core.logging import configure_logging
from backend.app.realtime.ws import router as realtime_router
from backend.app.services.brain.service import BrainError, BrainService
from backend.app.services.errors import DomainError
from brain_engine.vault.structure import initialize_vault

logger = logging.getLogger("aicos")


async def _brain_sync_loop(settings: Settings) -> None:
    """Sinkronisasi awal + (bila BRAIN_SYNC_WATCHER=true) pemindaian berkala perubahan dari Obsidian."""
    from backend.app.database.session import get_session_factory

    def run_once() -> None:
        with get_session_factory()() as db:
            result = BrainService(settings).sync(db, actor_label="sinkronisasi otomatis")
        if result.changed or result.embeddings_updated:
            logger.info("Sinkronisasi Brain: %s", result.summary())

    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:  # noqa: BLE001 — database mati tidak boleh menghentikan aplikasi
            logger.warning(
                "Sinkronisasi Brain gagal (database belum siap?). Dicoba lagi nanti.", exc_info=True
            )
        if not settings.brain_sync_watcher:
            return
        await asyncio.sleep(settings.brain_sync_interval_seconds)


async def _publish_loop(settings: Settings) -> None:
    """Penjadwal upload (Phase 8): approval kedaluwarsa, upload macet, job jatuh tempo → antrean."""
    from backend.app.database.session import get_session_factory
    from backend.app.services import publishing

    def run_once() -> dict[str, int]:
        with get_session_factory()() as db:
            return publishing.tick(db, settings)

    while True:
        try:
            result = await asyncio.to_thread(run_once)
            if any(result.values()):
                logger.info("Penjadwal publishing: %s", result)
        except Exception:  # noqa: BLE001 — database mati tidak boleh menghentikan aplikasi
            logger.warning(
                "Penjadwal publishing gagal (database belum siap?). Dicoba lagi nanti.", exc_info=True
            )
        await asyncio.sleep(settings.publish_tick_seconds)


async def _housekeeping_loop(settings: Settings) -> None:
    """Housekeeping terjadwal (Phase 10): temp, snapshot analytics, Brain Keeper, standup, laporan, backup."""
    from backend.app.database.session import get_session_factory
    from backend.app.services import housekeeping

    def run_once() -> dict[str, str]:
        with get_session_factory()() as db:
            return housekeeping.tick(db, settings)

    await asyncio.sleep(10)  # beri waktu sinkronisasi Brain & migrasi lebih dulu
    while True:
        try:
            ran = await asyncio.to_thread(run_once)
            if ran:
                logger.info("Housekeeping: %s", ran)
        except Exception:  # noqa: BLE001 — database mati tidak boleh menghentikan aplikasi
            logger.warning("Housekeeping gagal (database belum siap?). Dicoba lagi nanti.", exc_info=True)
        await asyncio.sleep(settings.housekeeping_interval_seconds)


def create_app() -> FastAPI:
    settings = get_settings()  # gagal cepat bila konfigurasi tidak aman
    configure_logging(settings.log_level, settings.log_path, settings.secret_values())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        created = initialize_vault(settings.brain_path, settings.app_timezone)
        if created:
            logger.info("Vault Brain diinisialisasi di %s (%d item baru)", settings.brain_path, len(created))
        settings.storage_root.mkdir(parents=True, exist_ok=True)
        for sub in ("temp", "audio", "images", "videos", "subtitles", "artifacts"):
            (settings.storage_root / sub).mkdir(exist_ok=True)
        settings.backup_root.mkdir(parents=True, exist_ok=True)
        logger.info(
            "AI Company OS %s mulai (env=%s, ai_provider=%s, publishing_enabled=%s, kill_switch=%s)",
            APP_VERSION,
            settings.app_env,
            settings.ai_provider,
            settings.publishing_enabled,
            settings.kill_switch,
        )
        if settings.jwt_secret_is_ephemeral:
            logger.warning(
                "JWT_SECRET kosong: memakai rahasia sementara. Semua sesi login hilang saat backend restart. "
                "Jalankan scripts setup untuk membuat JWT_SECRET permanen di .env."
            )
        brain = BrainService(settings)
        if settings.brain_git_versioning and not brain.versioning_enabled:
            logger.warning(
                "BRAIN_GIT_VERSIONING aktif tetapi git tidak ditemukan: riwayat versi Brain nonaktif."
            )
        try:
            if brain.ensure_versioning():
                logger.info("Repository Git vault Brain dibuat di %s", settings.brain_path)
        except Exception:  # noqa: BLE001
            logger.exception("Gagal menyiapkan Git vault Brain")
        try:
            from backend.app.database.session import get_session_factory
            from backend.app.services.agent_templates import sync_builtin_agent_templates
            from backend.app.services.employees import ensure_executive_layer
            from backend.app.services.mission_templates import sync_builtin_templates

            with get_session_factory()() as db:
                if sync_builtin_templates(db):
                    logger.info("Template misi bawaan disinkronkan")
                if sync_builtin_agent_templates(db):
                    logger.info("Agent template bawaan disinkronkan")
                if ensure_executive_layer(db):
                    logger.info("Executive Layer (AI CEO, Operations Manager, Brain Keeper) dibuat")
        except Exception:  # noqa: BLE001 — database belum siap tidak boleh menghentikan start
            logger.warning(
                "Gagal menyinkronkan template/Executive Layer (database belum siap?)", exc_info=True
            )
        if settings.app_env != "test":
            try:
                from ai_engine.orchestrator.runtime import setup_checkpointer

                await asyncio.to_thread(setup_checkpointer, settings.database_url)
                if settings.orchestrator_queue == "thread":
                    from backend.app.database.session import get_session_factory
                    from backend.app.services.orchestration import recover_stale_runs

                    def _recover() -> int:
                        with get_session_factory()() as db:
                            # satu proses: run `running` saat start PASTI terputus
                            return recover_stale_runs(db, settings, stale_seconds=0)

                    recovered = await asyncio.to_thread(_recover)
                    if recovered:
                        logger.info("Run terputus dipulihkan dari checkpoint: %d", recovered)
            except Exception:  # noqa: BLE001
                logger.warning("Checkpointer LangGraph belum siap (database belum siap?)", exc_info=True)
        tasks: list[asyncio.Task[None]] = []
        if settings.app_env != "test":
            tasks.append(asyncio.create_task(_brain_sync_loop(settings)))
            tasks.append(asyncio.create_task(_publish_loop(settings)))
            tasks.append(asyncio.create_task(_housekeeping_loop(settings)))
        yield
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        logger.info("AI Company OS berhenti")

    app = FastAPI(
        title="AI Company OS API",
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_logging(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if incoming.isalnum() and len(incoming) <= 64 else uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "Unhandled error",
                extra={"request_id": request_id, "method": request.method, "path": request.url.path},
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "Terjadi kesalahan internal.", "request_id": request_id},
            )
        duration = round((time.perf_counter() - start) * 1000, 1)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "%s %s -> %s",
            request.method,
            request.url.path,
            response.status_code,
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration,
            },
        )
        return response

    @app.exception_handler(BrainError)
    async def brain_error_handler(_: Request, exc: BrainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, **exc.extra})

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, **exc.extra})

    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(brain_router)
    app.include_router(mission_router)
    app.include_router(company_router)
    app.include_router(orchestration_router)
    app.include_router(content_router)
    app.include_router(project_router)
    app.include_router(publishing_router)
    app.include_router(finance_router)
    app.include_router(analytics_router)
    app.include_router(office_router)
    app.include_router(system_router)
    app.include_router(realtime_router)
    _mount_frontend(app, settings)
    return app


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    """Sajikan build React dari backend (satu origin): dipakai aplikasi desktop & deploy satu port.

    Satu origin membuat cookie refresh (`SameSite=strict`), WebSocket, dan CORS bekerja tanpa pengecualian.
    Rute API tetap diprioritaskan; path `/api/...` yang tidak dikenal tetap 404 JSON, bukan halaman SPA.
    """
    dist = settings.resolve_path(settings.frontend_dist_path)
    index = dist / "index.html"
    if not settings.serve_frontend or not index.is_file():
        return
    root = dist.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith(("api/", "docs", "redoc", "openapi.json")):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / full_path).resolve()
        if full_path and root in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        # rute klien (mis. /office) → index.html; jangan cache agar versi baru langsung terpakai
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    logger.info("Frontend disajikan dari %s", root)


app = create_app()
