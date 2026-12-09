"""WebSocket AI Office: event real-time dari Redis pub/sub, terautentikasi + RBAC.

Protokol:
1. Klien membuka `/api/v1/realtime/ws` lalu dalam 5 detik mengirim `{"type": "auth", "token": "<access>"}`
   (token TIDAK ditaruh di URL agar tidak tercatat di log). Tanpa token valid → ditutup kode 4401;
   tanpa permission `missions:read` → 4403.
2. Server membalas `{"type": "ready"}` lalu meneruskan setiap event `{"type": "event", "event": {...}}`.
3. Klien dapat mengirim `{"type": "ping"}` (dibalas `pong`) dan `{"type": "auth", ...}` baru untuk
   memperpanjang koneksi sebelum access token kedaluwarsa. Token kedaluwarsa / sesi dicabut → 4401.
4. Bila event bus (Redis) tidak tersedia, koneksi ditutup 1011 — UI menampilkan "offline", bukan status palsu.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from backend.app.core.config import Settings, get_settings
from backend.app.database.session import get_session_factory
from backend.app.realtime.events import CHANNEL
from backend.app.security.deps import AuthFailed, CurrentUser, authenticate_token
from backend.app.security.tokens import TokenError, decode_access_token
from backend.app.services.audit import record_event

router = APIRouter(prefix="/api/v1")
log = logging.getLogger("aicos.realtime")

AUTH_TIMEOUT_SECONDS = 5.0
REVALIDATE_SECONDS = 60.0
REQUIRED_PERMISSION = "missions:read"


class _Rejected(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _authenticate(settings: Settings, token: str) -> tuple[CurrentUser, datetime]:
    with get_session_factory()() as db:
        try:
            user = authenticate_token(db, settings, token)
            expires_at = decode_access_token(settings, token).expires_at
        except (AuthFailed, TokenError) as exc:
            raise _Rejected(4401, "invalid_token") from exc
        if not user.has(REQUIRED_PERMISSION):
            record_event(
                action="access.denied",
                outcome="denied",
                actor_type="user",
                actor_id=user.user.id,
                actor_label=user.user.username,
                resource_type="endpoint",
                resource_id="WS /api/v1/realtime/ws",
                details={"missing_permissions": [REQUIRED_PERMISSION]},
            )
            raise _Rejected(4403, "forbidden")
        return user, expires_at


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    try:
        await websocket.send_json({"type": "error", "code": code, "reason": reason})
        await websocket.close(code=code, reason=reason)
    except Exception:  # noqa: BLE001 — klien mungkin sudah menutup
        pass


@router.websocket("/realtime/ws")
async def office_socket(websocket: WebSocket) -> None:
    settings = get_settings()
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
        token = first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None
        if not isinstance(token, str) or not token:
            raise _Rejected(4401, "auth_required")
        user, expires_at = await run_in_threadpool(_authenticate, settings, token)
    except _Rejected as exc:
        await _close(websocket, exc.code, exc.reason)
        return
    except (TimeoutError, ValueError, WebSocketDisconnect):
        await _close(websocket, 4401, "auth_required")
        return

    client = aioredis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=3)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(CHANNEL)
    except Exception:  # noqa: BLE001
        await _close(websocket, 1011, "event_bus_unavailable")
        await client.aclose()
        return

    state: dict[str, Any] = {"token": token, "expires_at": expires_at}
    await websocket.send_json(
        {
            "type": "ready",
            "user": user.user.username,
            "expires_at": expires_at.isoformat(),
            "server_time": datetime.now(UTC).isoformat(),
        }
    )

    async def receive_loop() -> None:
        while True:
            message = await websocket.receive_json()
            kind = message.get("type") if isinstance(message, dict) else None
            if kind == "ping":
                await websocket.send_json({"type": "pong", "server_time": datetime.now(UTC).isoformat()})
            elif kind == "auth" and isinstance(message.get("token"), str):
                _, new_expiry = await run_in_threadpool(_authenticate, settings, message["token"])
                state.update(token=message["token"], expires_at=new_expiry)
                await websocket.send_json({"type": "reauthenticated", "expires_at": new_expiry.isoformat()})

    async def forward_loop() -> None:
        last_check = asyncio.get_running_loop().time()
        while True:
            if datetime.now(UTC) >= state["expires_at"]:
                raise _Rejected(4401, "token_expired")
            now = asyncio.get_running_loop().time()
            if now - last_check >= REVALIDATE_SECONDS:  # sesi dicabut / logout → putus
                await run_in_threadpool(_authenticate, settings, state["token"])
                last_check = now
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and isinstance(message.get("data"), str):
                try:
                    event = json.loads(message["data"])
                except ValueError:
                    continue
                await websocket.send_text(json.dumps({"type": "event", "event": event}))

    tasks = [asyncio.create_task(receive_loop()), asyncio.create_task(forward_loop())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if isinstance(exc, _Rejected):
                await _close(websocket, exc.code, exc.reason)
            elif isinstance(exc, WebSocketDisconnect) or exc is None:
                pass
            else:
                log.warning("WebSocket office ditutup karena %s", type(exc).__name__)
                await _close(websocket, 1011, "event_bus_unavailable")
    finally:
        for task in tasks:
            task.cancel()
        try:
            await pubsub.unsubscribe(CHANNEL)
            await pubsub.aclose()
            await client.aclose()
        except Exception:  # noqa: BLE001
            pass
