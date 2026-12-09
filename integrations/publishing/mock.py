"""Adapter MOCK: mensimulasikan upload tanpa menghubungi platform mana pun. Hasilnya TIDAK tayang.

Bukti "upload" ditulis ke `storage/published-mock/<platform>/<idempotency_key>.json`; panggilan ulang dengan
idempotency key yang sama mengembalikan hasil yang sama (tidak ada upload ganda).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from integrations.publishing.base import PublishError, PublishRequest, PublishResult


class MockAdapter:
    name = "mock"
    mock = True

    def __init__(self, receipts_dir: Path) -> None:
        self.receipts_dir = receipts_dir

    def publish(self, request: PublishRequest) -> PublishResult:
        if not request.video_path.is_file():
            raise PublishError("File video tidak ditemukan.", permanent=True)
        folder = self.receipts_dir / request.platform
        folder.mkdir(parents=True, exist_ok=True)
        receipt = folder / f"{request.idempotency_key}.json"
        if receipt.exists():
            data = json.loads(receipt.read_text(encoding="utf-8"))
            return PublishResult(data["external_id"], data["url"], True, {"replayed": True})
        external_id = "mock-" + hashlib.sha256(request.idempotency_key.encode()).hexdigest()[:16]
        data = {
            "external_id": external_id,
            "url": "",
            "platform": request.platform,
            "video": request.video_path.name,
            "metadata": request.metadata,
            "visibility": request.visibility,
            "uploaded_at": datetime.now(UTC).isoformat(),
            "note": "MOCK — tidak diunggah ke platform mana pun.",
        }
        tmp = receipt.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(receipt)
        return PublishResult(external_id, "", True, {"receipt": str(receipt.name)})
