"""Entry point FastAPI.

Jalankan dari root repository:
    uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.admin_routes import router as admin_router
from backend.app.api.auth_routes import router as auth_router
from backend.app.api.routes import router
from backend.app.core.config import APP_VERSION, get_settings
from backend.app.core.logging import configure_logging
from brain_engine.vault.structure import initialize_vault

logger = logging.getLogger("aicos")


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
        yield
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

    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    return app


app = create_app()
