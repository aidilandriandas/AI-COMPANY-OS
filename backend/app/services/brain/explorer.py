"""Brain Explorer lanjutan (Phase 10): Graph View, Ask the Brain, Agent Mind View, Memory Inbox,
Pin/Lock/Archive, Timeline, Export ZIP, dan Brain Keeper (ringkasan harian).

* **Ask the Brain** memakai penjawab **ekstraktif MOCK** (tanpa LLM): kalimat jawaban diambil apa adanya dari
  catatan hasil pencarian dan setiap kalimat diberi sitasi `[n]` ke catatan sumbernya. Tanpa karangan.
* **Memory Inbox**: usulan AI Employee di `_inbox/` hanya diterapkan setelah Manager menyetujui.
* Brain Keeper menulis sebagai AI Employee `ai-brain-keeper` (aturan agent: tidak boleh menyentuh
  `00-company/`, `06-playbooks/`, policy, atau catatan terkunci).
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.models import ContextSnapshot, MemoryLink, MemoryNote
from backend.app.services.audit import RequestContext, record_event
from backend.app.services.brain import index as brain_index
from backend.app.services.brain.service import (
    BrainActor,
    BrainConflict,
    BrainForbidden,
    BrainNotFound,
    BrainService,
    BrainValidationError,
)
from brain_engine.vault.notes import as_bool, parse_note, serialize_note

KEEPER_CODE = "ai-brain-keeper"
ASK_PROVIDER = "mock-extractive-v1"

# ---------------------------------------------------------------------------- Graph View


def graph(
    db: Session, *, mission: str | None = None, note_type: str | None = None, limit: int = 300
) -> dict[str, Any]:
    """Node = catatan, edge = wikilink yang terselesaikan. Dibatasi `limit` node dengan derajat tertinggi."""
    notes_q = select(
        MemoryNote.path,
        MemoryNote.title,
        MemoryNote.note_type,
        MemoryNote.mission,
        MemoryNote.pinned,
        MemoryNote.locked,
        MemoryNote.status,
        MemoryNote.trust,
    )
    if mission:
        notes_q = notes_q.where(MemoryNote.mission == mission)
    if note_type:
        notes_q = notes_q.where(MemoryNote.note_type == note_type)
    rows = {r.path: r for r in db.execute(notes_q)}
    edges_raw = db.execute(
        select(MemoryNote.path, MemoryLink.target_path)
        .join(MemoryNote, MemoryNote.id == MemoryLink.source_note_id)
        .where(MemoryLink.target_path.is_not(None))
    ).all()
    edges = {(s, t) for s, t in edges_raw if s in rows and t in rows and s != t}
    degree: Counter[str] = Counter()
    for s, t in edges:
        degree[s] += 1
        degree[t] += 1
    ranked = sorted(rows, key=lambda p: (-degree[p], p))
    keep = set(ranked[: max(1, min(limit, 1000))])
    nodes = [
        {
            "id": p,
            "title": rows[p].title or p,
            "type": rows[p].note_type,
            "mission": rows[p].mission,
            "pinned": rows[p].pinned,
            "locked": rows[p].locked,
            "archived": rows[p].status == "archived",
            "trust": rows[p].trust,
            "degree": degree[p],
        }
        for p in sorted(keep)
    ]
    return {
        "nodes": nodes,
        "edges": [{"source": s, "target": t} for s, t in sorted(edges) if s in keep and t in keep],
        "total_notes": len(rows),
        "truncated": len(rows) > len(keep),
    }


# ---------------------------------------------------------------------------- Ask the Brain

_STOP = frozenset(
    "yang dan atau untuk dengan dari pada ini itu ada apa bagaimana kenapa mengapa siapa kapan dimana "
    "di ke the and for with what how why who when where is are was were of to in on a an".split()
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w-]{3,}", text.lower()) if w not in _STOP]


def _clean(sentence: str) -> str:
    s = re.sub(r"^[#>*\-\s|]+", "", sentence).strip()
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    return s


def ask(
    db: Session, brain: BrainService, question: str, *, mission: str | None = None, limit: int = 5
) -> dict[str, Any]:
    question = question.strip()
    if not 3 <= len(question) <= 500:
        raise BrainValidationError("Pertanyaan harus 3–500 karakter.")
    terms = _terms(question)
    embedder = brain.embedder()
    filters = brain_index.SearchFilters(mission=mission)
    if embedder is None:
        hits = brain_index.keyword_search(db, question, 8, filters)
    else:
        hits = brain_index.hybrid_search(db, question, embedder, 8, filters)
    if not hits and terms:
        # kata kunci tunggal terkuat sebagai cadangan (tsquery AND bisa terlalu ketat)
        hits = brain_index.keyword_search(db, max(terms, key=len), 8, filters)
    notes = {
        n.path: n
        for n in db.scalars(
            select(MemoryNote).where(
                MemoryNote.path.in_([h.path for h in hits]),
                func.jsonb_array_length(MemoryNote.secret_findings) == 0,
                or_(MemoryNote.status.is_(None), MemoryNote.status != "archived"),
            )
        )
    }
    scored: list[tuple[float, int, str, str]] = []  # (skor, urutan hit, path, kalimat)
    for rank, hit in enumerate(hits):
        note = notes.get(hit.path)
        if note is None:
            continue
        for raw in _SENTENCE.split(note.body):
            sentence = _clean(raw)
            if not 25 <= len(sentence) <= 400 or sentence.startswith(("---", "```", "_Dibuat")):
                continue
            words = set(_terms(sentence))
            overlap = len(words & set(terms))
            if overlap == 0:
                continue
            scored.append((overlap + hit.score * 0.5 - rank * 0.05, rank, hit.path, sentence))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked: list[tuple[str, str]] = []
    per_note: Counter[str] = Counter()
    for _, _, path, sentence in scored:
        if per_note[path] >= 2 or any(sentence == s for _, s in picked):
            continue
        picked.append((path, sentence))
        per_note[path] += 1
        if len(picked) >= limit:
            break
    order: list[str] = []
    for path, _ in picked:
        if path not in order:
            order.append(path)
    citations = [
        {
            "n": i + 1,
            "path": p,
            "title": notes[p].title or p,
            "trust": notes[p].trust,
            "excerpt": next(s for q, s in picked if q == p)[:300],
        }
        for i, p in enumerate(order)
    ]
    if picked:
        answer = "\n".join(f"- {s} [{order.index(p) + 1}]" for p, s in picked)
    else:
        answer = "Brain belum memiliki catatan yang menjawab pertanyaan ini."
    return {
        "question": question,
        "answer": answer,
        "citations": citations,
        "provider": ASK_PROVIDER,
        "mock": True,
        "note": (
            "MOCK ekstraktif: jawaban disusun dari kalimat asli catatan Brain (tanpa LLM, tanpa karangan). "
            "Catatan bertanda 'unverified' perlu dicek sebelum dipakai."
        ),
    }


# ---------------------------------------------------------------------------- Agent Mind View


def mind(db: Session, agent: str, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ContextSnapshot)
        .where(ContextSnapshot.agent == agent)
        .order_by(ContextSnapshot.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return [snapshot_out(s, with_content=False) for s in rows]


def snapshot_out(s: ContextSnapshot, *, with_content: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(s.id),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "purpose": s.purpose,
        "agent": s.agent,
        "mission": s.mission,
        "task_path": s.task_path,
        "provider": s.provider,
        "model": s.model,
        "token_budget": s.token_budget,
        "token_estimate": s.token_estimate,
        "sections": s.sections,
    }
    if with_content:
        out["content"] = s.content
    return out


# ---------------------------------------------------------------------------- Memory Inbox

_PROPOSAL = re.compile(r"````markdown\n(.*)\n````", re.S)


def inbox(db: Session, *, include_resolved: bool = False) -> list[dict[str, Any]]:
    q = select(MemoryNote).where(MemoryNote.path.like("\\_inbox/%")).order_by(MemoryNote.path.desc())
    if not include_resolved:
        q = q.where(or_(MemoryNote.status.is_(None), MemoryNote.status == "pending"))
    return [
        {
            "path": n.path,
            "title": n.title,
            "status": n.status or "pending",
            "target": n.frontmatter.get("target"),
            "agent": n.agent or n.frontmatter.get("agent"),
            "created": n.note_created,
            "decided_by": n.frontmatter.get("decided_by"),
        }
        for n in db.scalars(q)
    ]


def resolve_proposal(
    db: Session,
    brain: BrainService,
    actor: BrainActor,
    path: str,
    *,
    approve: bool,
    note: str = "",
    context: RequestContext | None = None,
) -> dict[str, Any]:
    if actor.kind != "human":
        raise BrainForbidden("Hanya Manager yang dapat memutuskan usulan memori.")
    if not path.startswith("_inbox/"):
        raise BrainValidationError("Bukan usulan di _inbox/.")
    doc = brain.read_note(db, path)
    parsed = parse_note(doc.content)
    fm = dict(parsed.frontmatter)
    if fm.get("status", "pending") != "pending":
        raise BrainConflict("Usulan ini sudah diputuskan.", current_hash=doc.content_hash)
    target = str(fm.get("target") or "")
    applied = None
    if approve:
        match = _PROPOSAL.search(parsed.body)
        if not target or match is None:
            raise BrainValidationError("Format usulan tidak dikenali (target / isi tidak ditemukan).")
        proposed = match.group(1).replace("``` `", "````")
        try:
            base = brain.read_note(db, target).content_hash
        except BrainNotFound:
            base = None
        applied = brain.write_note(
            db,
            actor,
            target,
            proposed,
            base_hash=base,
            message=f"usulan disetujui dari {fm.get('agent', 'agent')}",
            context=context,
            action="brain.proposal.applied",
        ).path
    fm["status"] = "approved" if approve else "rejected"
    fm["decided_by"] = actor.label
    fm["decided_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    if note.strip():
        fm["decision_note"] = note.strip()[:500]
    brain.write_note(
        db,
        actor,
        path,
        serialize_note(fm, parsed.body),
        base_hash=doc.content_hash,
        message=f"usulan {'disetujui' if approve else 'ditolak'}",
        context=context,
        action="brain.proposal.approved" if approve else "brain.proposal.rejected",
    )
    return {"path": path, "status": fm["status"], "applied_to": applied}


# ---------------------------------------------------------------------------- Pin / Lock / Archive


def set_flags(
    db: Session,
    brain: BrainService,
    actor: BrainActor,
    path: str,
    *,
    base_hash: str,
    pinned: bool | None = None,
    locked: bool | None = None,
    archived: bool | None = None,
    context: RequestContext | None = None,
) -> dict[str, Any]:
    if actor.kind != "human":
        raise BrainForbidden("Hanya Manager yang dapat mem-pin, mengunci, atau mengarsipkan catatan.")
    doc = brain.read_note(db, path)
    if doc.content_hash != base_hash:
        raise BrainConflict(
            "Catatan sudah berubah sejak Anda membukanya. Muat ulang dulu.", current_hash=doc.content_hash
        )
    parsed = parse_note(doc.content)
    fm = dict(parsed.frontmatter)
    changes: list[str] = []
    if pinned is not None and as_bool(fm.get("pinned", False)) != pinned:
        fm["pinned"] = pinned
        changes.append("pin" if pinned else "lepas pin")
    if locked is not None and as_bool(fm.get("locked", False)) != locked:
        fm["locked"] = locked
        changes.append("kunci" if locked else "buka kunci")
    if archived is not None and (fm.get("status") == "archived") != archived:
        fm["status"] = "archived" if archived else "active"
        changes.append("arsip" if archived else "aktifkan")
    if not changes:
        return {"path": doc.path, "content_hash": doc.content_hash, "changes": []}
    result = brain.write_note(
        db,
        actor,
        doc.path,
        serialize_note(fm, parsed.body),
        base_hash=base_hash,
        message=", ".join(changes),
        context=context,
        action="brain.note.flags",
    )
    return {"path": result.path, "content_hash": result.content_hash, "changes": changes}


# ---------------------------------------------------------------------------- Timeline & Export


def timeline(brain: BrainService, *, limit: int = 100, mission: str | None = None) -> list[dict[str, Any]]:
    entries = []
    for info, files in brain.git.log_all(limit * (3 if mission else 1)):
        if mission and not any(f.startswith(f"01-missions/{mission}/") for f in files):
            continue
        entries.append(
            {
                "commit": info.commit,
                "short": info.short,
                "author": info.author,
                "date": info.date,
                "message": info.message,
                "files": files[:20],
                "file_count": len(files),
            }
        )
        if len(entries) >= limit:
            break
    return entries


def export_zip(
    brain: BrainService, temp_dir: Path, actor: BrainActor, context: RequestContext | None = None
) -> tuple[Path, int]:
    """ZIP seluruh vault (tanpa `.git`). Kompatibel Obsidian: cukup ekstrak dan buka sebagai vault."""
    temp_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    handle = tempfile.NamedTemporaryFile(prefix=f"brain-{stamp}-", suffix=".zip", dir=temp_dir, delete=False)
    handle.close()
    target = Path(handle.name)
    count = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(brain.vault.rglob("*")):
            rel = file.relative_to(brain.vault)
            if not file.is_file() or rel.parts[0] in (".git", ".trash") or file.name.startswith(".brain-"):
                continue
            zf.write(file, f"brain/{rel.as_posix()}")
            count += 1
    record_event(
        action="brain.export",
        outcome="success",
        actor_type=actor.audit_type,
        actor_id=actor.user_id,
        actor_label=actor.label,
        resource_type="brain",
        resource_id=None,
        context=context,
        details={"files": count, "bytes": target.stat().st_size},
    )
    return target, count


# ---------------------------------------------------------------------------- Brain Keeper


@dataclass
class KeeperResult:
    path: str
    changes: int
    stale: int
    duplicates: int
    inbox: int


def keeper_daily(db: Session, brain: BrainService, *, now: datetime | None = None) -> KeeperResult:
    """Ringkasan harian Brain Keeper → `07-daily/<tanggal>-brain-keeper.md` (ditimpa bila diulang)."""
    now = now or datetime.now(UTC)
    tz = ZoneInfo(brain.settings.app_timezone)
    day = now.astimezone(tz).date().isoformat()
    since = (now - timedelta(days=1)).isoformat()
    changes = brain.git.log_all(500, since=since)
    touched: Counter[str] = Counter()
    for _, files in changes:
        for f in files:
            touched[f.split("/", 1)[0]] += 1
    health = brain.health(db)
    idx = health.get("index", {})
    stale = list(idx.get("stale", []))
    duplicates = list(idx.get("duplicates", []))
    pending = inbox(db)
    learnings = [f for _, files in changes for f in files if f.startswith("05-learnings/")]
    folder_lines = "\n".join(f"| {k} | {v} |" for k, v in sorted(touched.items())) or "| — | 0 |"
    body = (
        f"\n# Brain Keeper — {day}\n\n"
        f"_Ringkasan otomatis oleh {KEEPER_CODE} ({now:%Y-%m-%d %H:%M} UTC). Fakta dari vault & index._\n\n"
        "## Perubahan 24 jam terakhir\n\n"
        f"{len(changes)} commit Brain.\n\n| Folder | Perubahan |\n|---|---|\n{folder_lines}\n\n"
        "## Pelajaran baru\n\n"
        + (
            "\n".join(f"- [[{p.removesuffix('.md')}]]" for p in sorted(set(learnings))[:20])
            or "- (tidak ada)"
        )
        + "\n\n## Perlu perhatian Manager\n\n"
        f"- Usulan memori menunggu di Memory Inbox: **{len(pending)}**\n"
        f"- Catatan usang (> 90 hari, status aktif): **{len(stale)}**\n"
        f"- Kelompok catatan duplikat (isi identik): **{len(duplicates)}**\n"
        f"- Frontmatter rusak: **{len(idx.get('frontmatter_errors', []))}** · "
        f"link belum terselesaikan: **{idx.get('unresolved_links', 0)}**\n"
        + "".join(f"  - usang: [[{p.removesuffix('.md')}]]\n" for p in stale[:10])
        + "".join(f"  - duplikat: {', '.join(g[:3])}\n" for g in duplicates[:10])
        + "\nBrain Keeper tidak menghapus apa pun; Manager memutuskan arsip / forget di Brain Explorer.\n"
    )
    fm = {"type": "daily", "agent": KEEPER_CODE, "tags": ["brain-keeper", "daily"]}
    path = f"07-daily/{day}-brain-keeper.md"
    actor = BrainActor("agent", KEEPER_CODE)
    for _ in range(3):
        try:
            try:
                base = brain.read_note(db, path).content_hash
            except BrainNotFound:
                base = None
            brain.write_note(
                db,
                actor,
                path,
                serialize_note(fm, body),
                base_hash=base,
                message="ringkasan harian Brain Keeper",
            )
            break
        except BrainConflict:
            continue
    return KeeperResult(path, len(changes), len(stale), len(duplicates), len(pending))
