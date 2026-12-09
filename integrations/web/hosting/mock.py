"""Deploy MOCK: TIDAK menghubungi penyedia hosting mana pun dan situs TIDAK online.

Bukti "deploy" ditulis ke `storage/published-mock/website/<idempotency_key>.json`; panggilan ulang dengan
idempotency key yang sama mengembalikan hasil yang sama.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from integrations.publishing.base import PublishError, PublishResult
from integrations.web.hosting import DeployRequest


class MockDeployAdapter:
    name = "mock"
    mock = True

    def __init__(self, receipts_dir: Path) -> None:
        self.receipts_dir = receipts_dir

    def deploy(self, request: DeployRequest) -> PublishResult:
        if not request.bundle_path.is_file():
            raise PublishError("Bundle situs tidak ditemukan.", permanent=True)
        if hashlib.sha256(request.bundle_path.read_bytes()).hexdigest() != request.bundle_sha256:
            raise PublishError("SHA-256 bundle tidak cocok dengan yang di-approve.", permanent=True)
        folder = self.receipts_dir / "website"
        folder.mkdir(parents=True, exist_ok=True)
        receipt = folder / f"{request.idempotency_key}.json"
        if receipt.exists():
            data = json.loads(receipt.read_text(encoding="utf-8"))
            return PublishResult(data["external_id"], "", True, {**data["detail"], "replayed": True})
        external_id = "mock-deploy-" + hashlib.sha256(request.idempotency_key.encode()).hexdigest()[:12]
        detail = {
            "site_id": request.site_id or "mock-site-" + request.site_name,
            "site_name": request.site_name,
        }
        data = {
            "external_id": external_id,
            "detail": detail,
            "bundle_sha256": request.bundle_sha256,
            "deployed_at": datetime.now(UTC).isoformat(),
            "note": "MOCK — situs tidak di-deploy ke mana pun dan tidak online.",
        }
        tmp = receipt.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(receipt)
        return PublishResult(external_id, "", True, detail)


class MockPostAdapter:
    """Posting promosi MOCK: tidak memposting ke platform mana pun."""

    name = "mock"
    mock = True

    def __init__(self, receipts_dir: Path) -> None:
        self.receipts_dir = receipts_dir

    def post(self, platform: str, text: str, idempotency_key: str) -> PublishResult:
        folder = self.receipts_dir / platform
        folder.mkdir(parents=True, exist_ok=True)
        receipt = folder / f"{idempotency_key}.json"
        if receipt.exists():
            data = json.loads(receipt.read_text(encoding="utf-8"))
            return PublishResult(data["external_id"], "", True, {"replayed": True})
        external_id = "mock-post-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:12]
        data = {
            "external_id": external_id,
            "platform": platform,
            "text": text,
            "posted_at": datetime.now(UTC).isoformat(),
            "note": "MOCK — tidak diposting ke platform mana pun.",
        }
        tmp = receipt.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(receipt)
        return PublishResult(external_id, "", True, {"receipt": receipt.name})
