"""Catatan Brain: keamanan path, parsing frontmatter YAML, dan serialisasi.

File Markdown di vault adalah sumber kebenaran. Modul ini tidak menyentuh database.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from brain_engine.vault.structure import VAULT_FOLDERS

NOTE_TYPES: tuple[str, ...] = (
    "company",
    "mission",
    "task",
    "agent",
    "knowledge",
    "decision",
    "learning",
    "playbook",
    "daily",
    "proposal",
    "policy",
    "note",
)

# tipe bawaan berdasarkan folder teratas
FOLDER_TYPES: dict[str, str] = {
    "00-company": "company",
    "01-missions": "mission",
    "02-agents": "agent",
    "03-knowledge": "knowledge",
    "04-decisions": "decision",
    "05-learnings": "learning",
    "06-playbooks": "playbook",
    "07-daily": "daily",
    "_inbox": "proposal",
}

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_HEADING_RE = re.compile(r"^#[ \t]+(.+?)\s*#*\s*$", re.MULTILINE)
_SAFE_SEGMENT_RE = re.compile(r"^[^<>:\"|?*\x00-\x1f\\/]+$")
_WINDOWS_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}
MAX_PATH_LENGTH = 240


class NotePathError(ValueError):
    """Path catatan tidak valid atau keluar dari vault."""


class FrontmatterError(ValueError):
    """Frontmatter YAML tidak valid."""


def normalize_note_path(raw: str) -> str:
    """Memvalidasi path relatif catatan dan mengembalikan bentuk POSIX (`folder/nama.md`).

    Menolak path absolut, `..`, folder tersembunyi (`.git`, `.obsidian`), nama yang tidak sah di
    Windows, dan file selain `.md`. Folder teratas wajib salah satu folder vault resmi.
    """
    value = (raw or "").strip().replace("\\", "/")
    if not value:
        raise NotePathError("Path catatan kosong.")
    if len(value) > MAX_PATH_LENGTH:
        raise NotePathError("Path catatan terlalu panjang.")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise NotePathError("Path catatan harus relatif terhadap vault.")
    parts = [p for p in value.split("/") if p not in ("", ".")]
    if not parts:
        raise NotePathError("Path catatan kosong.")
    for part in parts:
        if part == "..":
            raise NotePathError("Path tidak boleh keluar dari vault.")
        if part.startswith("."):
            raise NotePathError("Folder/file tersembunyi tidak boleh diakses.")
        if not _SAFE_SEGMENT_RE.match(part) or part.endswith((" ", ".")):
            raise NotePathError(f"Nama '{part}' mengandung karakter yang tidak diizinkan.")
        if part.split(".")[0].lower() in _WINDOWS_RESERVED:
            raise NotePathError(f"Nama '{part}' dicadangkan oleh Windows.")
    if not parts[-1].lower().endswith(".md"):
        raise NotePathError("Catatan Brain harus berupa file .md.")
    if len(parts) < 2 or parts[0] not in VAULT_FOLDERS:
        raise NotePathError(
            "Catatan harus berada di salah satu folder vault: " + ", ".join(VAULT_FOLDERS) + "."
        )
    return "/".join(parts)


def resolve_in_vault(vault: Path, rel_path: str) -> Path:
    """Path absolut di dalam vault. Pemeriksaan kedua setelah normalisasi (mis. symlink)."""
    rel = normalize_note_path(rel_path)
    root = vault.resolve()
    full = (root / PurePosixPath(rel)).resolve()
    if root != full and root not in full.parents:
        raise NotePathError("Path tidak boleh keluar dari vault.")
    return full


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_jsonable(v) for v in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


@dataclass
class ParsedNote:
    frontmatter: dict[str, Any]
    body: str
    has_frontmatter: bool
    frontmatter_error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def parse_note(text: str, *, strict: bool = False) -> ParsedNote:
    """Memisahkan frontmatter YAML dan isi. `strict=True` melempar FrontmatterError bila YAML rusak."""
    if text.startswith("﻿"):
        text = text[1:]
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return ParsedNote({}, text, has_frontmatter=False)
    raw_yaml = match.group(1)
    body = text[match.end() :]
    try:
        data = yaml.safe_load(raw_yaml) if raw_yaml.strip() else {}
    except yaml.YAMLError as exc:
        message = f"Frontmatter YAML tidak valid: {getattr(exc, 'problem', None) or exc}"
        if strict:
            raise FrontmatterError(message) from exc
        return ParsedNote({}, body, has_frontmatter=True, frontmatter_error=message)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        message = "Frontmatter harus berupa pasangan key: value."
        if strict:
            raise FrontmatterError(message)
        return ParsedNote({}, body, has_frontmatter=True, frontmatter_error=message)
    return ParsedNote(_jsonable(data), body, has_frontmatter=True)


def serialize_note(frontmatter: dict[str, Any], body: str) -> str:
    dumped = yaml.safe_dump(
        _jsonable(frontmatter), allow_unicode=True, sort_keys=False, default_flow_style=None, width=1000
    ).strip()
    if not body.startswith("\n"):
        body = "\n" + body
    return f"---\n{dumped}\n---{body}" if body.strip() else f"---\n{dumped}\n---\n"


def default_type_for(rel_path: str) -> str:
    return FOLDER_TYPES.get(rel_path.split("/", 1)[0], "note")


def extract_title(frontmatter: dict[str, Any], body: str, rel_path: str) -> str:
    title = frontmatter.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()[:300]
    match = _HEADING_RE.search(body)
    if match:
        return match.group(1).strip()[:300]
    return PurePosixPath(rel_path).stem[:300]


def as_tag_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = re.split(r"[,\s]+", value)
    elif isinstance(value, list):
        items = [str(v) for v in value]
    else:
        items = [str(value)]
    return sorted({t.strip().lstrip("#") for t in items if t and t.strip().lstrip("#")})[:50]


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "ya"}
    return bool(value)


def new_note_id() -> str:
    return f"mem_{uuid.uuid4().hex}"
