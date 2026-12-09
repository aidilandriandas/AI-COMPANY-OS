"""Phase 10: Brain Explorer lanjutan — Graph, Ask the Brain (MOCK ekstraktif), Mind View, Memory Inbox,
Pin/Lock/Archive, Timeline, Export ZIP, Brain Keeper."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.services.brain.context import build_context
from backend.app.services.brain.service import BrainActor, BrainForbidden, BrainService
from backend.tests.conftest import auth
from backend.tests.test_brain_api import audit, put, read
from brain_engine.vault.notes import parse_note
from brain_engine.versioning.git_vault import git_available

pytestmark = pytest.mark.skipif(not git_available(), reason="git tidak terpasang")

API = "/api/v1/brain"


def seed(client: TestClient, token: str) -> None:
    put(
        client,
        token,
        "03-knowledge/kopi.md",
        "# Kopi Nusantara\n\nKopi arabika Gayo ditanam di dataran tinggi Aceh pada ketinggian 1.200 meter. "
        "Lihat juga [[03-knowledge/teh]].\n",
    )
    put(client, token, "03-knowledge/teh.md", "# Teh\n\nTeh hitam populer di Jawa Barat.\n")


def test_graph_and_ask_with_citations(
    db_client: TestClient, manager_token: str, operator_token: str, viewer_token: str
) -> None:
    assert db_client.get(f"{API}/graph", headers=auth(viewer_token)).status_code == 403
    seed(db_client, manager_token)
    graph = db_client.get(f"{API}/graph?type=knowledge", headers=auth(operator_token)).json()
    ids = {n["id"] for n in graph["nodes"]}
    assert {"03-knowledge/kopi.md", "03-knowledge/teh.md"} <= ids
    assert {"source": "03-knowledge/kopi.md", "target": "03-knowledge/teh.md"} in graph["edges"]

    body = db_client.post(
        f"{API}/ask", headers=auth(operator_token), json={"question": "Di mana kopi arabika Gayo ditanam?"}
    ).json()
    assert body["mock"] is True and body["provider"] == "mock-extractive-v1"
    assert body["citations"][0]["path"] == "03-knowledge/kopi.md"
    # jawaban = kalimat asli catatan + sitasi, bukan teks karangan
    assert "Kopi arabika Gayo ditanam di dataran tinggi Aceh" in body["answer"] and "[1]" in body["answer"]

    none = db_client.post(
        f"{API}/ask", headers=auth(operator_token), json={"question": "zzqx kuantum"}
    ).json()
    assert none["citations"] == [] and "belum memiliki" in none["answer"]
    assert (
        db_client.post(f"{API}/ask", headers=auth(operator_token), json={"question": "a"}).status_code == 422
    )


def test_flags_pin_lock_archive_are_manager_only(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    seed(db_client, manager_token)
    note = read(db_client, manager_token, "03-knowledge/kopi.md")
    body = {"path": note["path"], "base_hash": note["content_hash"], "pinned": True, "locked": True}
    assert db_client.post(f"{API}/note/flags", headers=auth(operator_token), json=body).status_code == 403
    done = db_client.post(f"{API}/note/flags", headers=auth(manager_token), json=body)
    assert done.status_code == 200, done.text
    assert done.json()["changes"] == ["pin", "kunci"]
    # hash lama sekarang usang → konflik, bukan menimpa diam-diam
    stale = db_client.post(f"{API}/note/flags", headers=auth(manager_token), json={**body, "archived": True})
    assert stale.status_code == 409

    fm = parse_note((get_settings().brain_path / "03-knowledge/kopi.md").read_text()).frontmatter
    assert fm["pinned"] is True and fm["locked"] is True
    with get_session_factory()() as db, pytest.raises(BrainForbidden):
        BrainService(get_settings()).write_note(
            db,
            BrainActor("agent", "ai-writer"),
            "03-knowledge/kopi.md",
            "# ubah\n",
            base_hash=done.json()["content_hash"],
        )

    archived = db_client.post(
        f"{API}/note/flags",
        headers=auth(manager_token),
        json={"path": note["path"], "base_hash": done.json()["content_hash"], "archived": True},
    )
    assert archived.json()["changes"] == ["arsip"]
    with get_session_factory()() as db:
        built = build_context(db, get_settings(), query="kopi arabika gayo")
    assert "03-knowledge/kopi.md" not in built.content  # catatan arsip tidak masuk konteks agent
    assert audit("brain.note.flags")


def test_memory_inbox_apply_and_reject(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    settings = get_settings()
    brain = BrainService(settings)
    agent = BrainActor("agent", "ai-writer")
    with get_session_factory()() as db:
        one = brain.propose(
            db,
            agent,
            target_path="06-playbooks/hook.md",
            content="---\ntype: playbook\n---\n# Hook\n\nBuka dengan pertanyaan.\n",
            reason="QC naik",
        )
        two = brain.propose(
            db, agent, target_path="00-company/nilai.md", content="# Nilai\n\nBaru.\n", reason="x"
        )
    items = db_client.get(f"{API}/inbox", headers=auth(manager_token)).json()
    assert {i["path"] for i in items} >= {one.path, two.path}
    assert next(i for i in items if i["path"] == one.path)["target"] == "06-playbooks/hook.md"

    denied = db_client.post(
        f"{API}/inbox/resolve", headers=auth(operator_token), json={"path": one.path, "approve": True}
    )
    assert denied.status_code == 403
    ok = db_client.post(
        f"{API}/inbox/resolve", headers=auth(manager_token), json={"path": one.path, "approve": True}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"path": one.path, "status": "approved", "applied_to": "06-playbooks/hook.md"}
    assert "Buka dengan pertanyaan." in (settings.brain_path / "06-playbooks/hook.md").read_text()

    rejected = db_client.post(
        f"{API}/inbox/resolve",
        headers=auth(manager_token),
        json={"path": two.path, "approve": False, "note": "tidak sesuai"},
    ).json()
    assert rejected["status"] == "rejected" and rejected["applied_to"] is None
    assert not (settings.brain_path / "00-company/nilai.md").exists()
    again = db_client.post(
        f"{API}/inbox/resolve", headers=auth(manager_token), json={"path": two.path, "approve": True}
    )
    assert again.status_code == 409
    pending = {i["path"] for i in db_client.get(f"{API}/inbox", headers=auth(manager_token)).json()}
    assert one.path not in pending and two.path not in pending


def test_mind_view_timeline_export_and_keeper(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    seed(db_client, manager_token)
    with get_session_factory()() as db:
        build_context(db, get_settings(), agent="ai-writer", query="kopi", purpose="task_run", record=True)
        db.commit()
    snaps = db_client.get(f"{API}/mind?agent=ai-writer", headers=auth(operator_token)).json()
    assert snaps[0]["purpose"] == "task_run" and snaps[0]["token_estimate"] > 0 and "content" not in snaps[0]
    full = db_client.get(f"{API}/mind/{snaps[0]['id']}", headers=auth(operator_token)).json()
    assert "03-knowledge/kopi.md" in full["content"]

    timeline = db_client.get(f"{API}/timeline?limit=5", headers=auth(operator_token)).json()
    assert timeline and "03-knowledge/teh.md" in timeline[0]["files"]

    assert db_client.get(f"{API}/export", headers=auth(operator_token)).status_code == 403
    export = db_client.get(f"{API}/export", headers=auth(manager_token))
    assert export.status_code == 200 and export.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(export.content)).namelist()
    assert "brain/03-knowledge/kopi.md" in names and not any("/.git/" in n for n in names)
    assert audit("brain.export")
    assert not list((get_settings().storage_root / "temp").glob("brain-*.zip"))  # file sementara dibersihkan

    keeper = db_client.post(f"{API}/keeper/run", headers=auth(manager_token)).json()
    assert keeper["path"].startswith("07-daily/") and keeper["changes"] >= 2
    text = (get_settings().brain_path / keeper["path"]).read_text()
    assert "agent: ai-brain-keeper" in text and "Perubahan 24 jam terakhir" in text and "03-knowledge" in text
    again = db_client.post(f"{API}/keeper/run", headers=auth(manager_token)).json()
    assert again["path"] == keeper["path"]  # idempotent per hari
