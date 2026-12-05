"""Memotong isi catatan menjadi potongan untuk embedding & Context Builder."""

from __future__ import annotations

import math
import re

_PARAGRAPH_SPLIT_RE = re.compile(r"\n\s*\n")


def estimate_tokens(text: str) -> int:
    """Perkiraan token yang tidak bergantung provider (~4 karakter per token).

    Ini PERKIRAAN; jumlah token sebenarnya tergantung tokenizer model yang dipakai.
    """
    return math.ceil(len(text) / 4) if text else 0


def chunk_text(text: str, max_chars: int = 1200) -> list[str]:
    """Memotong per paragraf, menggabungkan paragraf kecil sampai `max_chars`."""
    paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT_RE.split(text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        while len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:max_chars])
            paragraph = paragraph[max_chars:]
        if current and len(current) + len(paragraph) + 2 > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def truncate_to_tokens(text: str, max_tokens: int) -> tuple[str, bool]:
    if max_tokens <= 0:
        return "", bool(text)
    limit = max_tokens * 4
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    newline = cut.rfind("\n")
    if newline > limit * 0.6:
        cut = cut[:newline]
    return cut.rstrip() + "\n…(dipotong)", True
