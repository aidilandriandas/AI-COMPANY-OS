"""Layanan Brain: baca/tulis vault dengan aturan keamanan memori, versi Git, indeks, dan audit.

Aturan (MASTER_PROMPT 5.4):
1. Rahasia dilarang masuk Brain → secret scanner sebelum setiap penulisan.
2. Konten dari web/sumber luar → `trust: unverified`, diperlakukan sebagai data.
3. Aturan perusahaan, policy, dan playbook hanya diubah Manager (agent wajib lewat `_inbox`).
4. `locked: true` tidak dapat diubah/dihapus agent.
5. Setiap penulisan tercatat di audit log (siapa, kapan, file, diff).

Konflik: setiap perubahan membawa `base_hash`. Bila file sudah berubah (mis. diedit di Obsidian),
penulisan ditolak — tidak pernah menimpa diam-diam.
"""

from __future__ import annotations

import difflib
import logging
import os
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.models import MemoryEmbedding, MemoryLink, MemoryNote
from backend.app.services.audit import RequestContext, record_event
from backend.app.services.brain import index as brain_index
from brain_engine.security.secret_scanner import SecretFinding, scan_text
from brain_engine.vault.notes import (
    FrontmatterError,
    NotePathError,
    as_bool,
    content_hash,
    default_type_for,
    new_note_id,
    normalize_note_path,
    parse_note,
    resolve_in_vault,
    serialize_note,
)
from brain_engine.vault.structure import VAULT_FOLDERS
from brain_engine.vault.wikilinks import LinkResolver
from brain_engine.versioning.git_vault import (
    CommitInfo,
    VaultGit,
    VaultGitError,
    git_available,
    is_valid_commit,
)
from integrations.embeddings.provider import EmbeddingNotAvailable, EmbeddingProvider, get_embedding_provider

logger = logging.getLogger(__name__)

# Satu penulis dalam satu waktu (UI, sinkronisasi, agent) agar file, Git, dan indeks selalu konsisten.
_WRITE_LOCK = threading.RLock()

PROTECTED_FOLDERS: frozenset[str] = frozenset({"00-company", "06-playbooks"})
PROTECTED_TYPES: frozenset[str] = frozenset({"company", "policy", "playbook"})
AUDIT_DIFF_LIMIT = 6000


# ---------------------------------------------------------------------------- errors


class BrainError(Exception):
    status_code = 400

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra


class BrainNotFound(BrainError):
    status_code = 404


class BrainConflict(BrainError):
    status_code = 409


class BrainForbidden(BrainError):
    status_code = 403


class BrainValidationError(BrainError):
    status_code = 422


class SecretDetected(BrainValidationError):
    def __init__(self, findings: list[SecretFinding]) -> None:
        kinds = sorted({f.kind for f in findings})
        lines = sorted({f.line for f in findings})
        super().__init__(
            "Catatan ditolak: terdeteksi kemungkinan rahasia (API key/token/password). "
            "Rahasia dilarang disimpan di Brain — simpan di Settings/.env.",
            findings=[f.as_dict() for f in findings],
            kinds=kinds,
            lines=lines,
        )


# ---------------------------------------------------------------------------- actor


@dataclass(frozen=True)
class BrainActor:
    """Siapa yang menulis. `kind="agent"` = AI Employee (aturan lebih ketat)."""

    kind: Literal["human", "agent", "system"]
    label: str
    user_id: uuid.UUID | None = None

    @property
    def audit_type(self) -> Literal["user", "agent", "system"]:
        return "user" if self.kind == "human" else self.kind

    @property
    def git_author(self) -> tuple[str, str]:
        safe = "".join(ch for ch in self.label if ch.isalnum() or ch in "-_.")[:40] or self.kind
        suffix = {"human": "manager", "agent": "agent", "system": "system"}[self.kind]
        return (f"{self.label} ({suffix})", f"{safe}@{suffix}.aicos.local")


# ---------------------------------------------------------------------------- results


@dataclass
class NoteDocument:
    path: str
    content: str
    content_hash: str
    frontmatter: dict[str, Any]
    frontmatter_error: str | None
    body: str
    title: str
    note_type: str
    trust: str
    locked: bool
    pinned: bool
    size_bytes: int
    modified_at: datetime | None
    secret_findings: list[dict[str, Any]]
    outgoing_links: list[dict[str, Any]]
    backlinks: list[dict[str, str]]
    obsidian_uri: str


@dataclass
class WritePreview:
    path: str
    exists: bool
    content: str
    content_hash: str
    diff: str
    lines_added: int
    lines_removed: int
    secret_findings: list[dict[str, Any]]
    errors: list[str]
    warnings: list[str]


@dataclass
class WriteResult:
    path: str
    content_hash: str
    commit: str | None
    created: bool
    lines_added: int
    lines_removed: int


@dataclass
class SyncResult:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    secret_flagged: list[str] = field(default_factory=list)
    embeddings_updated: int = 0
    commit: str | None = None
    finished_at: datetime | None = None
    error: str | None = None

    @property
    def changed(self) -> bool:
        return bool(self.added or self.updated or self.removed)

    def summary(self) -> dict[str, Any]:
        return {
            "added": len(self.added),
            "updated": len(self.updated),
            "removed": len(self.removed),
            "skipped": len(self.skipped),
            "secret_flagged": len(self.secret_flagged),
            "embeddings_updated": self.embeddings_updated,
            "commit": self.commit,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "error": self.error,
        }


_last_sync: dict[str, SyncResult] = {}


def last_sync_result(vault: Path) -> SyncResult | None:
    return _last_sync.get(str(vault.resolve()))


# ---------------------------------------------------------------------------- helpers


def _diff(old: str, new: str, path: str) -> tuple[str, int, int]:
    lines = list(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True), f"a/{path}", f"b/{path}", n=2
        )
    )
    added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
    return "".join(lines), added, removed


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".aicos-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _top_folder(rel_path: str) -> str:
    return rel_path.split("/", 1)[0]


def _iter_vault_files(vault: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for root, dirs, names in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.lower().endswith(".md") and not name.startswith("."):
                full = Path(root) / name
                files.append((full.relative_to(vault).as_posix(), full))
    return files


# ---------------------------------------------------------------------------- service


class BrainService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.vault = settings.brain_path
        self.git = VaultGit(self.vault)

    # -------------------------------------------------------------- capabilities
    @property
    def versioning_enabled(self) -> bool:
        return self.settings.brain_git_versioning and git_available()

    def embedder(self) -> EmbeddingProvider | None:
        try:
            return get_embedding_provider(self.settings.embedding_provider, self.settings.embedding_model)
        except EmbeddingNotAvailable:
            return None

    def obsidian_uri(self, rel_path: str) -> str:
        from urllib.parse import quote

        vault_name = self.settings.brain_obsidian_vault_name.strip() or self.vault.resolve().name
        file_part = rel_path[:-3] if rel_path.lower().endswith(".md") else rel_path
        return f"obsidian://open?vault={quote(vault_name, safe='')}&file={quote(file_part, safe='')}"

    def ensure_versioning(self) -> bool:
        """Menyiapkan repository Git vault bila diaktifkan. True bila baru dibuat."""
        if not self.versioning_enabled:
            return False
        with _WRITE_LOCK:
            return self.git.init()

    def _now_iso(self) -> str:
        return datetime.now(ZoneInfo(self.settings.app_timezone)).isoformat(timespec="seconds")

    def _path(self, raw_path: str) -> tuple[str, Path]:
        try:
            rel = normalize_note_path(raw_path)
            return rel, resolve_in_vault(self.vault, rel)
        except NotePathError as exc:
            raise BrainValidationError(str(exc)) from exc

    # -------------------------------------------------------------- read
    def read_note(self, db: Session, raw_path: str) -> NoteDocument:
        rel, full = self._path(raw_path)
        if not full.is_file():
            raise BrainNotFound("Catatan tidak ditemukan.")
        text_content = _read(full)
        parsed = parse_note(text_content)
        note = db.scalar(select(MemoryNote).where(MemoryNote.path == rel))
        findings = scan_text(text_content, self.settings.secret_values())
        links: list[dict[str, Any]] = []
        if note is not None:
            for link in sorted(note.links, key=lambda item: (item.origin, item.target_raw)):
                links.append(
                    {
                        "target": link.target_raw,
                        "path": link.target_path,
                        "heading": link.heading,
                        "alias": link.alias,
                        "origin": link.origin,
                        "resolved": link.target_path is not None,
                    }
                )
        else:
            resolver = LinkResolver(brain_index.all_note_paths(db))
            from brain_engine.vault.wikilinks import parse_wikilinks

            for link in parse_wikilinks(parsed.body):
                target = resolver.resolve(link.target, rel)
                links.append(
                    {
                        "target": link.target,
                        "path": target,
                        "heading": link.heading,
                        "alias": link.alias,
                        "origin": "body",
                        "resolved": target is not None,
                    }
                )
        fm = parsed.frontmatter
        from brain_engine.vault.notes import extract_title

        stat = full.stat()
        return NoteDocument(
            path=rel,
            # isi catatan yang berisi rahasia tidak dikirim ke browser
            content="" if findings else text_content,
            content_hash=content_hash(text_content),
            frontmatter={} if findings else fm,
            frontmatter_error=parsed.frontmatter_error,
            body="" if findings else parsed.body,
            title=extract_title(fm, parsed.body, rel),
            note_type=str(fm.get("type") or default_type_for(rel)),
            trust=str(fm.get("trust") or "unverified"),
            locked=as_bool(fm.get("locked", False)),
            pinned=as_bool(fm.get("pinned", False)),
            size_bytes=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
            secret_findings=[f.as_dict() for f in findings],
            outgoing_links=links,
            backlinks=[{"path": p, "title": t} for p, t in brain_index.backlinks(db, rel)],
            obsidian_uri=self.obsidian_uri(rel),
        )

    def tree(self, db: Session) -> list[dict[str, Any]]:
        """Pohon folder + catatan dari filesystem, dilengkapi metadata indeks."""
        meta = {
            row.path: row
            for row in db.execute(
                select(
                    MemoryNote.path,
                    MemoryNote.title,
                    MemoryNote.note_type,
                    MemoryNote.mission,
                    MemoryNote.agent,
                    MemoryNote.tags,
                    MemoryNote.locked,
                    MemoryNote.pinned,
                    MemoryNote.trust,
                    func.jsonb_array_length(MemoryNote.secret_findings).label("secret_count"),
                )
            )
        }
        root: dict[str, Any] = {"name": "", "path": "", "kind": "folder", "children": []}
        folders: dict[str, dict[str, Any]] = {"": root}

        def folder_node(rel_dir: str) -> dict[str, Any]:
            if rel_dir in folders:
                return folders[rel_dir]
            parent = folder_node(str(PurePosixPath(rel_dir).parent) if "/" in rel_dir else "")
            node = {"name": PurePosixPath(rel_dir).name, "path": rel_dir, "kind": "folder", "children": []}
            parent["children"].append(node)
            folders[rel_dir] = node
            return node

        if self.vault.is_dir():
            for folder in VAULT_FOLDERS:
                if (self.vault / folder).is_dir():
                    folder_node(folder)
            for dirpath, dirs, _ in os.walk(self.vault):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                rel_dir = Path(dirpath).relative_to(self.vault).as_posix()
                if rel_dir != "." and _top_folder(rel_dir) in VAULT_FOLDERS:
                    folder_node(rel_dir)
            for rel, _full in _iter_vault_files(self.vault):
                parent = str(PurePosixPath(rel).parent)
                parent = "" if parent == "." else parent
                if parent and _top_folder(parent) not in VAULT_FOLDERS:
                    continue
                row = meta.get(rel)
                folder_node(parent)["children"].append(
                    {
                        "name": PurePosixPath(rel).name,
                        "path": rel,
                        "kind": "note",
                        "indexed": row is not None,
                        "title": row.title if row else PurePosixPath(rel).stem,
                        "note_type": row.note_type if row else default_type_for(rel),
                        "mission": row.mission if row else None,
                        "agent": row.agent if row else None,
                        "tags": list(row.tags) if row else [],
                        "locked": bool(row.locked) if row else False,
                        "pinned": bool(row.pinned) if row else False,
                        "trust": row.trust if row else "unverified",
                        "has_secrets": bool(row.secret_count) if row else False,
                    }
                )

        def sort(node: dict[str, Any]) -> None:
            node["children"].sort(key=lambda c: (c["kind"] != "folder", c["name"].lower()))
            for child in node["children"]:
                if child["kind"] == "folder":
                    sort(child)

        sort(root)
        return root["children"]

    # -------------------------------------------------------------- write policy
    def _check_policy(
        self,
        actor: BrainActor,
        rel: str,
        old_fm: dict[str, Any] | None,
        new_fm: dict[str, Any],
    ) -> None:
        if actor.kind == "human":
            return
        if actor.kind == "system":
            # proses internal (usulan _inbox, sinkronisasi) — hanya boleh menulis ke _inbox
            if _top_folder(rel) != "_inbox":
                raise BrainForbidden("Proses sistem hanya dapat menulis ke _inbox.")
            return
        if old_fm is not None and as_bool(old_fm.get("locked", False)):
            raise BrainForbidden("Catatan terkunci (locked) dan tidak dapat diubah oleh AI Employee.")
        types = {str(new_fm.get("type") or default_type_for(rel))}
        if old_fm:
            types.add(str(old_fm.get("type") or ""))
        if _top_folder(rel) in PROTECTED_FOLDERS or types & PROTECTED_TYPES:
            raise BrainForbidden(
                "Aturan perusahaan, policy, dan playbook hanya dapat diubah Manager. "
                "AI Employee harus mengajukan usulan ke _inbox untuk direview Manager.",
                propose_to_inbox=True,
            )
        if _top_folder(rel) == "_inbox":
            raise BrainForbidden("Gunakan fungsi usulan memori untuk menulis ke _inbox.")
        if as_bool(new_fm.get("locked", False)) or as_bool(new_fm.get("pinned", False)):
            raise BrainForbidden("AI Employee tidak dapat mengunci atau mem-pin catatan.")

    def _normalize_frontmatter(
        self, actor: BrainActor, rel: str, new_fm: dict[str, Any], old_fm: dict[str, Any] | None
    ) -> dict[str, Any]:
        fm = dict(new_fm)
        now = self._now_iso()
        old = old_fm or {}
        ordered: dict[str, Any] = {}
        ordered["id"] = fm.pop("id", None) or old.get("id") or new_note_id()
        ordered["type"] = fm.pop("type", None) or old.get("type") or default_type_for(rel)
        for key in ("mission", "agent", "status"):
            if key in fm:
                ordered[key] = fm.pop(key)
        if actor.kind == "agent":
            source = str(fm.pop("source", None) or "agent")
            fm.pop("trust", None)
            # konten dari agent/web selalu dianggap belum terverifikasi
            ordered["source"] = source
            ordered["trust"] = "unverified"
        else:
            ordered["source"] = fm.pop("source", None) or old.get("source") or "manager"
            ordered["trust"] = fm.pop("trust", None) or (
                "unverified" if ordered["source"] in ("web", "agent") else "verified"
            )
        ordered["locked"] = as_bool(fm.pop("locked", old.get("locked", False)))
        ordered.update(fm)
        ordered["created"] = old.get("created") or new_fm.get("created") or now
        ordered["updated"] = now
        return ordered

    def prepare(
        self, actor: BrainActor, raw_path: str, content: str
    ) -> tuple[str, Path, str, str | None, dict[str, Any] | None]:
        """Validasi + normalisasi isi. Mengembalikan (rel, full, final_content, old_content, old_fm)."""
        rel, full = self._path(raw_path)
        max_bytes = self.settings.brain_max_note_kb * 1024
        if len(content.encode("utf-8")) > max_bytes:
            raise BrainValidationError(f"Catatan terlalu besar (maks {self.settings.brain_max_note_kb} KB).")
        try:
            parsed = parse_note(content.replace("\r\n", "\n"), strict=True)
        except FrontmatterError as exc:
            raise BrainValidationError(str(exc)) from exc
        old_content = _read(full) if full.is_file() else None
        old_fm = parse_note(old_content).frontmatter if old_content is not None else None
        self._check_policy(actor, rel, old_fm, parsed.frontmatter)
        fm = self._normalize_frontmatter(actor, rel, parsed.frontmatter, old_fm)
        final = serialize_note(fm, parsed.body)
        return rel, full, final, old_content, old_fm

    def preview(self, actor: BrainActor, raw_path: str, content: str) -> WritePreview:
        errors: list[str] = []
        warnings: list[str] = []
        try:
            rel, _full, final, old_content, old_fm = self.prepare(actor, raw_path, content)
        except BrainError as exc:
            rel = raw_path
            return WritePreview(rel, False, "", "", "", 0, 0, [], [exc.message], [])
        findings = scan_text(final, self.settings.secret_values())
        if findings:
            errors.append(SecretDetected(findings).message)
        if old_fm and as_bool(old_fm.get("locked", False)):
            warnings.append("Catatan ini terkunci (locked). Hanya Manager yang dapat mengubahnya.")
        diff, added, removed = _diff(old_content or "", final, rel)
        return WritePreview(
            path=rel,
            exists=old_content is not None,
            content=final,
            content_hash=content_hash(final),
            diff=diff,
            lines_added=added,
            lines_removed=removed,
            secret_findings=[f.as_dict() for f in findings],
            errors=errors,
            warnings=warnings,
        )

    # -------------------------------------------------------------- write
    def write_note(
        self,
        db: Session,
        actor: BrainActor,
        raw_path: str,
        content: str,
        *,
        base_hash: str | None,
        message: str = "",
        context: RequestContext | None = None,
        action: str | None = None,
    ) -> WriteResult:
        with _WRITE_LOCK:
            try:
                rel, full, final, old_content, _old_fm = self.prepare(actor, raw_path, content)
            except BrainError as exc:
                self._audit_denied(actor, raw_path, exc, context)
                raise
            if old_content is None and base_hash is not None:
                raise BrainConflict(
                    "Catatan sudah dihapus atau dipindahkan sejak Anda membukanya.", current_hash=None
                )
            if old_content is not None:
                current = content_hash(old_content)
                if base_hash is None:
                    raise BrainConflict("Catatan dengan path ini sudah ada.", current_hash=current)
                if base_hash != current:
                    raise BrainConflict(
                        "Catatan sudah berubah (mungkin diedit di Obsidian) sejak Anda membukanya. "
                        "Muat ulang untuk melihat versi terbaru, "
                        "atau simpan perubahan Anda sebagai salinan konflik.",
                        current_hash=current,
                        conflict_path=self._conflict_path(rel),
                    )
            findings = scan_text(final, self.settings.secret_values())
            if findings:
                exc = SecretDetected(findings)
                self._audit_denied(actor, rel, exc, context)
                raise exc
            if old_content == final:
                return WriteResult(rel, content_hash(final), None, False, 0, 0)

            diff, added, removed = _diff(old_content or "", final, rel)
            _atomic_write(full, final)
            created = old_content is None
            verb = "buat" if created else "ubah"
            commit = self._commit(
                [rel],
                f"brain: {verb} {rel}" + (f" — {message.strip()[:200]}" if message.strip() else ""),
                actor,
            )
            embedder = self.embedder()
            brain_index.index_note(
                db,
                rel_path=rel,
                text_content=final,
                findings=[],
                file_mtime=datetime.fromtimestamp(full.stat().st_mtime, UTC),
                embedder=embedder,
            )
            if created:
                brain_index.relink_all(db)
            db.commit()
        record_event(
            action=action or ("brain.note.created" if created else "brain.note.updated"),
            outcome="success",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="brain_note",
            resource_id=content_hash(rel)[:32],
            context=context,
            details={
                "path": rel,
                "old_hash": content_hash(old_content) if old_content is not None else None,
                "new_hash": content_hash(final),
                "commit": commit,
                "lines_added": added,
                "lines_removed": removed,
                "message": message.strip()[:200],
                "diff": diff[:AUDIT_DIFF_LIMIT] + ("\n…(dipotong)" if len(diff) > AUDIT_DIFF_LIMIT else ""),
            },
        )
        return WriteResult(rel, content_hash(final), commit, created, added, removed)

    def propose(
        self,
        db: Session,
        actor: BrainActor,
        *,
        target_path: str,
        content: str,
        reason: str,
        context: RequestContext | None = None,
    ) -> WriteResult:
        """AI Employee mengusulkan perubahan memori terlindungi → file baru di `_inbox/` (status pending)."""
        target_rel, _ = self._path(target_path)
        findings = scan_text(content, self.settings.secret_values())
        if findings:
            exc = SecretDetected(findings)
            self._audit_denied(actor, target_rel, exc, context)
            raise exc
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        slug = PurePosixPath(target_rel).stem[:60]
        rel = f"_inbox/{stamp}-{slug}-{uuid.uuid4().hex[:6]}.md"
        body = (
            f"\n# Usulan perubahan: {target_rel}\n\n**Alasan:** {reason.strip()[:1000]}\n\n"
            "## Isi yang diusulkan\n\n````markdown\n" + content.replace("````", "``` `") + "\n````\n"
        )
        fm = {
            "type": "proposal",
            "status": "pending",
            "target": target_rel,
            "agent": actor.label,
            "source": "agent",
            "trust": "unverified",
        }
        system = BrainActor("system", f"inbox:{actor.label}", None)
        result = self.write_note(
            db,
            system,
            rel,
            serialize_note(fm, body),
            base_hash=None,
            message=f"usulan dari {actor.label}",
            context=context,
            action="brain.proposal.created",
        )
        return result

    def delete_note(
        self,
        db: Session,
        actor: BrainActor,
        raw_path: str,
        *,
        base_hash: str,
        context: RequestContext | None = None,
    ) -> str | None:
        if actor.kind != "human":
            raise BrainForbidden("Hanya Manager yang dapat menghapus (Forget) catatan Brain.")
        with _WRITE_LOCK:
            rel, full = self._path(raw_path)
            if not full.is_file():
                raise BrainNotFound("Catatan tidak ditemukan.")
            old_content = _read(full)
            if content_hash(old_content) != base_hash:
                raise BrainConflict(
                    "Catatan sudah berubah sejak Anda membukanya. Muat ulang sebelum menghapus.",
                    current_hash=content_hash(old_content),
                )
            full.unlink()
            commit = self._commit([rel], f"brain: hapus {rel}", actor)
            brain_index.remove_note(db, rel)
            brain_index.relink_all(db)
            db.commit()
        record_event(
            action="brain.note.deleted",
            outcome="success",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="brain_note",
            resource_id=content_hash(rel)[:32],
            context=context,
            details={
                "path": rel,
                "old_hash": base_hash,
                "commit": commit,
                "lines_removed": len(old_content.splitlines()),
            },
        )
        return commit

    # -------------------------------------------------------------- history
    def _require_git(self) -> None:
        if not self.versioning_enabled:
            raise BrainValidationError(
                "Riwayat versi tidak tersedia: BRAIN_GIT_VERSIONING mati atau git belum terpasang."
            )
        if not self.git.initialized:
            self.ensure_versioning()

    def history(self, raw_path: str, limit: int = 50) -> list[CommitInfo]:
        rel, _ = self._path(raw_path)
        self._require_git()
        return self.git.history(rel, limit)

    def version(self, raw_path: str, commit: str) -> str:
        rel, _ = self._path(raw_path)
        self._require_git()
        if not is_valid_commit(commit):
            raise BrainValidationError("ID versi tidak valid.")
        content = self.git.show_file(commit, rel)
        if content is None:
            raise BrainNotFound("Versi catatan tidak ditemukan.")
        return content

    def commit_diff(self, raw_path: str, commit: str) -> str:
        rel, _ = self._path(raw_path)
        self._require_git()
        try:
            return self.git.diff_of_commit(commit, rel)
        except VaultGitError as exc:
            raise BrainValidationError(str(exc)) from exc

    def restore(
        self,
        db: Session,
        actor: BrainActor,
        raw_path: str,
        commit: str,
        *,
        base_hash: str | None,
        context: RequestContext | None = None,
    ) -> WriteResult:
        if actor.kind != "human":
            raise BrainForbidden("Hanya Manager yang dapat me-restore versi catatan.")
        old_version = self.version(raw_path, commit)
        return self.write_note(
            db,
            actor,
            raw_path,
            old_version,
            base_hash=base_hash,
            message=f"restore ke versi {commit[:7]}",
            context=context,
            action="brain.note.restored",
        )

    def _commit(self, paths: list[str], message: str, actor: BrainActor) -> str | None:
        if not self.versioning_enabled:
            return None
        try:
            if not self.git.initialized:
                self.git.init()
            return self.git.commit_paths(paths, message, actor.git_author)
        except VaultGitError:
            logger.exception("Commit Git vault gagal untuk %s", paths)
            return None

    def _conflict_path(self, rel: str) -> str:
        stamp = datetime.now(ZoneInfo(self.settings.app_timezone)).strftime("%Y%m%d-%H%M%S")
        p = PurePosixPath(rel)
        return str(p.with_name(f"{p.stem} (konflik {stamp}){p.suffix}"))

    def _audit_denied(
        self, actor: BrainActor, path: str, exc: BrainError, context: RequestContext | None
    ) -> None:
        details: dict[str, Any] = {"path": str(path)[:255], "reason": exc.message[:300]}
        if isinstance(exc, SecretDetected):
            details["secret_kinds"] = exc.extra.get("kinds", [])
            details["secret_lines"] = exc.extra.get("lines", [])
        record_event(
            action="brain.note.write_denied",
            outcome="denied" if isinstance(exc, BrainForbidden | SecretDetected) else "failure",
            actor_type=actor.audit_type,
            actor_id=actor.user_id,
            actor_label=actor.label,
            resource_type="brain_note",
            context=context,
            details=details,
        )

    # -------------------------------------------------------------- sync
    def sync(self, db: Session, *, actor_label: str = "sinkronisasi") -> SyncResult:
        """Mencocokkan indeks dengan isi vault (mis. perubahan dari Obsidian) lalu memberi versi Git.

        File berisi rahasia diindeks sebagai *flagged* (tanpa isi) dan TIDAK di-commit ke Git.
        """
        result = SyncResult()
        with _WRITE_LOCK:
            if not self.vault.is_dir():
                result.error = "Vault belum dibuat."
                return result
            indexed = {
                row.path: row
                for row in db.execute(
                    select(
                        MemoryNote.path, MemoryNote.content_hash, MemoryNote.file_mtime, MemoryNote.size_bytes
                    )
                )
            }
            embedder = self.embedder()
            seen: set[str] = set()
            changed_for_git: list[str] = []
            pending: list[tuple[str, str, list[SecretFinding], datetime]] = []
            for rel, full in _iter_vault_files(self.vault):
                try:
                    rel = normalize_note_path(rel)
                except NotePathError:
                    result.skipped.append(rel)
                    continue
                try:
                    stat = full.stat()
                except OSError:
                    continue
                if stat.st_size > self.settings.brain_max_note_kb * 1024:
                    result.skipped.append(rel)
                    continue
                seen.add(rel)
                mtime = datetime.fromtimestamp(stat.st_mtime, UTC)
                row = indexed.get(rel)
                if row is not None and row.file_mtime == mtime and row.size_bytes == stat.st_size:
                    continue
                text_content = _read(full)
                digest = content_hash(text_content)
                findings = scan_text(text_content, self.settings.secret_values())
                if findings:
                    result.secret_flagged.append(rel)
                if row is not None and row.content_hash == digest:
                    db.execute(
                        MemoryNote.__table__.update().where(MemoryNote.path == rel).values(file_mtime=mtime)
                    )
                    continue
                pending.append((rel, text_content, findings, mtime))
                (result.updated if row is not None else result.added).append(rel)
                if not findings:
                    changed_for_git.append(rel)

            removed = [p for p in indexed if p not in seen]
            for rel in removed:
                brain_index.remove_note(db, rel)
            result.removed = removed
            changed_for_git.extend(removed)

            if pending:
                resolver = LinkResolver(sorted(seen))
                for rel, text_content, findings, mtime in pending:
                    brain_index.index_note(
                        db,
                        rel_path=rel,
                        text_content=text_content,
                        findings=findings,
                        file_mtime=mtime,
                        embedder=embedder,
                        resolver=resolver,
                    )
            if result.added or result.removed:
                brain_index.relink_all(db)
            if embedder is not None:
                result.embeddings_updated = brain_index.reindex_embeddings(db, embedder)
                if result.embeddings_updated == 0:
                    brain_index.remove_stale_embedding_models(db, embedder)
            db.commit()
            if changed_for_git:
                result.commit = self._commit(
                    changed_for_git,
                    f"brain: sinkronisasi {len(changed_for_git)} perubahan dari luar aplikasi (Obsidian)",
                    BrainActor("system", actor_label),
                )
            result.finished_at = datetime.now(UTC)
            _last_sync[str(self.vault.resolve())] = result
        if result.changed or result.secret_flagged:
            record_event(
                action="brain.sync",
                outcome="success",
                actor_type="system",
                actor_label=actor_label,
                resource_type="brain",
                details={**result.summary(), "secret_flagged_paths": result.secret_flagged[:20]},
            )
        return result

    # -------------------------------------------------------------- health
    def health(self, db: Session) -> dict[str, Any]:
        from brain_engine.vault.structure import inspect_vault

        vault = inspect_vault(self.vault)
        total = db.scalar(select(func.count()).select_from(MemoryNote)) or 0
        by_type = {
            row[0]: row[1]
            for row in db.execute(
                select(MemoryNote.note_type, func.count())
                .group_by(MemoryNote.note_type)
                .order_by(MemoryNote.note_type)
            )
        }
        secret_paths = list(
            db.scalars(
                select(MemoryNote.path)
                .where(func.jsonb_array_length(MemoryNote.secret_findings) > 0)
                .order_by(MemoryNote.path)
            )
        )
        frontmatter_errors = list(
            db.scalars(
                select(MemoryNote.path)
                .where(MemoryNote.frontmatter_error.is_not(None))
                .order_by(MemoryNote.path)
            )
        )
        duplicates = [
            list(paths)
            for (paths,) in db.execute(
                select(func.array_agg(MemoryNote.path))
                .group_by(MemoryNote.content_hash)
                .having(func.count() > 1)
            )
        ]
        stale_before = datetime.now(UTC) - timedelta(days=90)
        stale = list(
            db.scalars(
                select(MemoryNote.path)
                .where(
                    MemoryNote.file_mtime < stale_before,
                    MemoryNote.status.in_(("active", "blocked")),
                )
                .order_by(MemoryNote.file_mtime)
                .limit(50)
            )
        )
        unresolved = (
            db.scalar(select(func.count()).select_from(MemoryLink).where(MemoryLink.target_path.is_(None)))
            or 0
        )
        embedder = self.embedder()
        embeddable = total - len(secret_paths)
        embedded = 0
        models: dict[str, int] = {}
        if embedder is not None:
            embedded = (
                db.scalar(
                    select(func.count(func.distinct(MemoryEmbedding.note_id))).where(
                        brain_index.current_space(embedder)
                    )
                )
                or 0
            )
        for model, count in db.execute(
            select(
                MemoryEmbedding.embedding_model, func.count(func.distinct(MemoryEmbedding.note_id))
            ).group_by(MemoryEmbedding.embedding_model)
        ):
            models[model] = count
        last = self.git.last_commit() if self.versioning_enabled else None
        sync = last_sync_result(self.vault)
        return {
            "vault": {
                "path": vault.path,
                "exists": vault.exists,
                "writable": vault.writable,
                "file_count": vault.note_count,
                "size_bytes": vault.size_bytes,
                "missing_folders": vault.missing_folders,
            },
            "index": {
                "notes": total,
                "by_type": by_type,
                "not_indexed": max(0, vault.note_count - total),
                "unresolved_links": unresolved,
                "frontmatter_errors": frontmatter_errors,
                "secret_flagged": secret_paths,
                "duplicates": duplicates,
                "stale": stale,
            },
            "embeddings": {
                "provider": self.settings.embedding_provider,
                "model": embedder.model if embedder else None,
                "available": embedder is not None,
                "is_mock": bool(embedder and embedder.name == "mock"),
                "embedded_notes": embedded,
                "embeddable_notes": embeddable,
                "pending": max(0, embeddable - embedded),
                "models": models,
            },
            "versioning": {
                "enabled": self.settings.brain_git_versioning,
                "git_available": git_available(),
                "initialized": self.git.initialized,
                "last_commit": last.__dict__ if last else None,
                "uncommitted_changes": self.git.uncommitted_count() if self.versioning_enabled else 0,
            },
            "sync": {
                "watcher_enabled": self.settings.brain_sync_watcher,
                "interval_seconds": self.settings.brain_sync_interval_seconds,
                "last": sync.summary() if sync else None,
            },
        }
