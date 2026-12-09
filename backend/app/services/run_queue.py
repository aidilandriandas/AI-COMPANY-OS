"""Antrean eksekusi task run.

* `celery` (default): pesan ke Redis, dikerjakan worker Celery terpisah (concurrency =
  MAX_CONCURRENT_WORKERS, acks_late — pesan dikirim ulang bila worker mati di tengah tugas).
* `thread`: thread pool di dalam proses API (MAX_CONCURRENT_WORKERS thread) — untuk satu komputer
  tanpa worker terpisah. Run yang terputus karena API restart dipulihkan saat startup.
"""

from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.app.core.config import get_settings

log = logging.getLogger("aicos.queue")
_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def _thread_pool() -> ThreadPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(
                max_workers=get_settings().max_concurrent_workers, thread_name_prefix="aicos-run"
            )
        return _pool


def _run_in_thread(run_id: uuid.UUID) -> None:
    from backend.app.services.orchestration import execute_run

    try:
        execute_run(run_id)
    except Exception:  # noqa: BLE001
        log.exception("Run %s gagal di thread pool", run_id)


def _dispatch(run_id: uuid.UUID, delay: float) -> str:
    settings = get_settings()
    if settings.orchestrator_queue == "celery":
        from workers.celery_app import run_task

        run_task.apply_async(args=[str(run_id)], countdown=max(0.0, delay))
        return "celery"
    if delay > 0:
        timer = threading.Timer(delay, lambda: _thread_pool().submit(_run_in_thread, run_id))
        timer.daemon = True
        timer.start()
    else:
        _thread_pool().submit(_run_in_thread, run_id)
    return "thread"


def enqueue_run(run_id: uuid.UUID, *, delay: float = 0.0) -> bool:
    """Masukkan run ke antrean. False bila broker tidak dapat dihubungi (run tetap `queued` di DB)."""
    try:
        _dispatch(run_id, delay)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Gagal memasukkan run %s ke antrean: %s", run_id, type(exc).__name__)
        return False


def _publish_in_thread(job_id: uuid.UUID) -> None:
    from backend.app.services.publishing import execute_job

    try:
        execute_job(job_id)
    except Exception:  # noqa: BLE001
        log.exception("Job publish %s gagal di thread pool", job_id)


def enqueue_publish(job_id: uuid.UUID) -> bool:
    """Masukkan job upload ke antrean yang sama dengan run agent. False bila broker tidak dapat dihubungi."""
    try:
        if get_settings().orchestrator_queue == "celery":
            from workers.celery_app import publish_job

            publish_job.apply_async(args=[str(job_id)])
        else:
            _thread_pool().submit(_publish_in_thread, job_id)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Gagal memasukkan job publish %s ke antrean: %s", job_id, type(exc).__name__)
        return False


def queue_status() -> dict[str, Any]:
    """Status worker NYATA (bukan asumsi): ping Celery atau keadaan thread pool."""
    settings = get_settings()
    if settings.orchestrator_queue == "thread":
        return {
            "backend": "thread",
            "workers_online": 1,
            "concurrency": settings.max_concurrent_workers,
            "broker_queue_length": None,
            "detail": "Runtime berjalan di dalam proses API (thread pool).",
        }
    try:
        from workers.celery_app import app as celery_app

        replies = celery_app.control.inspect(timeout=1.0).ping() or {}
    except Exception as exc:  # noqa: BLE001
        return {
            "backend": "celery",
            "workers_online": 0,
            "concurrency": settings.max_concurrent_workers,
            "broker_queue_length": None,
            "detail": f"Broker tidak dapat dihubungi ({type(exc).__name__}).",
        }
    length: int | None
    try:
        from backend.app.database.redis_client import get_redis
        from workers.celery_app import QUEUE_NAME

        length = int(get_redis().llen(QUEUE_NAME))  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001
        length = None
    online = len(replies)
    return {
        "backend": "celery",
        "workers_online": online,
        "concurrency": settings.max_concurrent_workers,
        "broker_queue_length": length,
        "detail": (
            f"{online} worker Celery aktif."
            if online
            else "Tidak ada worker Celery yang aktif — tugas tetap di antrean sampai worker dijalankan."
        ),
    }


def _meeting_in_thread(meeting_id: uuid.UUID) -> None:
    from backend.app.services.meetings import execute_meeting

    try:
        execute_meeting(meeting_id)
    except Exception:  # noqa: BLE001
        log.exception("Rapat %s gagal di thread pool", meeting_id)


def _dispatch_meeting(meeting_id: uuid.UUID) -> str:
    settings = get_settings()
    if settings.orchestrator_queue == "celery":
        from workers.celery_app import run_meeting

        run_meeting.apply_async(args=[str(meeting_id)])
        return "celery"
    _thread_pool().submit(_meeting_in_thread, meeting_id)
    return "thread"


def enqueue_meeting(meeting_id: uuid.UUID) -> bool:
    """Rapat AI Office dijalankan di worker yang sama dengan run agent. False bila broker tidak terhubung."""
    try:
        _dispatch_meeting(meeting_id)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Gagal memasukkan rapat %s ke antrean: %s", meeting_id, type(exc).__name__)
        return False
