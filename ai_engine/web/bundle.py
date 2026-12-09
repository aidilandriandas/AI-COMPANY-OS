"""Bundle situs deterministik: ZIP dengan urutan & timestamp tetap + manifest SHA-256 per file.

Input yang sama selalu menghasilkan byte ZIP yang sama, jadi SHA-256 bundle yang diikat ke approval Manager
dapat diverifikasi ulang tepat sebelum deploy.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import PurePosixPath

_FIXED_TIME = (2020, 1, 1, 0, 0, 0)
MAX_FILES = 2000
MAX_BYTES = 50 * 1024 * 1024


def safe_path(path: str) -> str:
    p = PurePosixPath(path)
    if not path or p.is_absolute() or ".." in p.parts or "\\" in path or path != str(p):
        raise ValueError(f"Path file tidak aman: {path!r}")
    return path


def manifest(files: dict[str, bytes]) -> dict[str, dict[str, object]]:
    return {
        safe_path(k): {"sha256": hashlib.sha256(v).hexdigest(), "bytes": len(v)}
        for k, v in sorted(files.items())
    }


def tree_hash(files: dict[str, bytes]) -> str:
    return hashlib.sha256(json.dumps(manifest(files), sort_keys=True).encode()).hexdigest()


def make_zip(files: dict[str, bytes]) -> bytes:
    if len(files) > MAX_FILES:
        raise ValueError(f"Terlalu banyak file ({len(files)} > {MAX_FILES})")
    if sum(len(v) for v in files.values()) > MAX_BYTES:
        raise ValueError("Ukuran situs melebihi batas")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(safe_path(name), date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            zf.writestr(info, files[name], compresslevel=6)
    return buf.getvalue()


def read_zip(data: bytes) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
            raise ValueError("Bundle terlalu besar")
        for info in infos:
            if info.is_dir():
                continue
            out[safe_path(info.filename)] = zf.read(info)
    return out


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
