"""Parser & resolver [[wikilink]] gaya Obsidian.

Didukung: `[[nama]]`, `[[folder/nama]]`, `[[nama|alias]]`, `[[nama#heading]]`, `[[nama#^blok|alias]]`,
dan embed `![[nama]]`. Tautan di dalam blok kode / inline code diabaikan.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

_FENCE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_WIKILINK_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")


@dataclass(frozen=True)
class WikiLink:
    raw: str
    target: str
    heading: str | None
    alias: str | None
    embed: bool


def _strip_code(text: str) -> str:
    text = _FENCE_RE.sub(lambda m: " " * len(m.group(0)), text)
    return _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), text)


def parse_wikilinks(text: str) -> list[WikiLink]:
    links: list[WikiLink] = []
    seen: set[tuple[str, str | None, str | None]] = set()
    for match in _WIKILINK_RE.finditer(_strip_code(text)):
        inner = match.group(2).strip()
        target_part, _, alias = inner.partition("|")
        target, _, heading = target_part.partition("#")
        target = target.strip()
        key = (target, heading.strip() or None, alias.strip() or None)
        if not target or key in seen:
            continue
        seen.add(key)
        links.append(
            WikiLink(
                raw=match.group(0),
                target=target,
                heading=key[1],
                alias=key[2],
                embed=match.group(1) == "!",
            )
        )
    return links


def link_targets_from_frontmatter(value: object) -> list[str]:
    """`links: ["[[a]]", "b"]` di frontmatter."""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    targets: list[str] = []
    for item in items:
        text = str(item).strip()
        found = parse_wikilinks(text)
        if found:
            targets.extend(link.target for link in found)
        elif text:
            targets.append(text)
    return targets


class LinkResolver:
    """Resolusi target wikilink ke path catatan, mengikuti aturan Obsidian.

    1. Path persis (dengan / tanpa `.md`).
    2. Relatif terhadap folder catatan sumber.
    3. Nama file (tanpa folder); bila ada beberapa, pilih path terpendek lalu urutan alfabet.
    Pencocokan tidak peka huruf besar/kecil, seperti Obsidian.
    """

    def __init__(self, note_paths: Iterable[str]) -> None:
        self._by_path: dict[str, str] = {}
        self._by_stem: dict[str, list[str]] = {}
        for path in note_paths:
            self._by_path[path.lower()] = path
            stem = PurePosixPath(path).stem.lower()
            self._by_stem.setdefault(stem, []).append(path)
        for paths in self._by_stem.values():
            paths.sort(key=lambda p: (p.count("/"), p))

    def resolve(self, target: str, source_path: str | None = None) -> str | None:
        clean = target.strip().replace("\\", "/").lstrip("/")
        if not clean:
            return None
        with_ext = clean if clean.lower().endswith(".md") else f"{clean}.md"
        direct = self._by_path.get(with_ext.lower())
        if direct:
            return direct
        if source_path:
            parent = PurePosixPath(source_path).parent
            relative = str(parent / with_ext)
            found = self._by_path.get(relative.lower())
            if found:
                return found
        if "/" not in clean:
            candidates = self._by_stem.get(PurePosixPath(with_ext).stem.lower())
            if candidates:
                return candidates[0]
        else:
            # [[sub/nama]] cocok dengan akhir path mana pun
            suffix = "/" + with_ext.lower()
            matches = sorted(
                (p for low, p in self._by_path.items() if low.endswith(suffix)),
                key=lambda p: (p.count("/"), p),
            )
            if matches:
                return matches[0]
        return None
