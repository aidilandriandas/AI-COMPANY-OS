"""Worker Celery untuk runtime agent (Phase 6) dan upload setelah approval (Phase 8).

Jalankan (dari root proyek):
    uv run celery -A workers.celery_app worker --loglevel=INFO
Windows: tambahkan `--pool=solo` (prefork tidak didukung di Windows).
"""

from __future__ import annotations

import logging
import sys
import uuid
from pathlib import Path
from typing import Any

# CLI `celery` menambahkan cwd ke sys.path hanya selama memuat app lalu menghapusnya lagi; salinan
# kedua di akhir sys.path memastikan paket proyek (ai_engine, integrations, ...) tetap dapat diimpor.
sys.path.append(str(Path(__file__).resolve().parents[1]))

from celery import Celery  # noqa: E402
from celery.signals import worker_ready  # noqa: E402

from backend.app.core.config import get_settings  # noqa: E402

QUEUE_NAME = "aicos-runs"
log = logging.getLogger("aicos.worker")

_settings = get_settings()
app = Celery("aicos", broker=_settings.redis_url)
app.conf.update(
    task_default_queue=QUEUE_NAME,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_concurrency=_settings.max_concurrent_workers,
    broker_connection_retry_on_startup=True,
    task_ignore_result=True,
    timezone="UTC",
)


@app.task(name="aicos.run_task")
def run_task(run_id: str) -> str:
    from backend.app.services.orchestration import execute_run

    return execute_run(uuid.UUID(run_id))


@app.task(name="aicos.publish_job")
def publish_job(job_id: str) -> str:
    """Upload satu job (Phase 8). Validasi approval/hash/Kill Switch dilakukan ulang di dalam."""
    from backend.app.services.publishing import execute_job

    return execute_job(uuid.UUID(job_id))


@app.task(name="aicos.run_meeting")
def run_meeting(meeting_id: str) -> str:
    """Rapat AI Office (Phase 10): peserta bicara bergiliran, ronde dibatasi OFFICE_MEETING_MAX_ROUNDS."""
    from backend.app.services.meetings import execute_meeting

    return execute_meeting(uuid.UUID(meeting_id))


@worker_ready.connect
def _on_worker_ready(**_: Any) -> None:
    from ai_engine.orchestrator.runtime import setup_checkpointer
    from backend.app.database.session import get_session_factory
    from backend.app.services.orchestration import recover_stale_runs

    settings = get_settings()
    setup_checkpointer(settings.database_url)
    with get_session_factory()() as db:
        recovered = recover_stale_runs(db, settings)
    log.info("Worker siap. Run macet yang dipulihkan: %s", recovered)
