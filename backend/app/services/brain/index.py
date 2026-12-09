"""Indeks Brain di PostgreSQL: metadata, tautan, full-text, dan embedding.

Semua fungsi menerima file sebagai sumber kebenaran; indeks dapat dibangun ulang kapan pun.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, func, not_, select, text
from sqlalchemy.orm import Session

from backend.app.models import MemoryEmbedding, MemoryLink, MemoryNote
from brain_engine.indexer.chunking import chunk_text
from brain_engine.security.secret_scanner import SecretFinding
from brain_engine.vault.notes import (
    as_bool,
    as_tag_list,
    content_hash,
    default_type_for,
    extract_title,
    parse_note,
)
from brain_engine.vault.wikilinks import LinkResolver, link_targets_from_frontmatter, parse_wikilinks
from integrations.embeddings.provider import EmbeddingProvider

logger = logging.getLogger(__name__)

_TS_CONFIG = "simple"
# Di bawah ini dianggap tidak relevan (untuk embedding mock: sisa tabrakan hash).
MIN_SEMANTIC_SIMILARITY = 0.1
_QUERY_TOKEN_RE = re.compile(r"[0-9a-zA-Zà-ÿÀ-ß]+")
HIGHLIGHT_START = "«"  # «
HIGHLIGHT_END = "»"  # »


def _short(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    return text_value[:limit] or None


def current_space(embedder: EmbeddingProvider) -> Any:
    """Vector hanya dapat dibandingkan dalam ruang yang sama: nama model DAN jumlah dimensi."""
    return and_(
        MemoryEmbedding.embedding_model == embedder.model,
        MemoryEmbedding.dimensions == embedder.dimensions,
    )


def all_note_paths(db: Session) -> list[str]:
    return list(db.scalars(select(MemoryNote.path)))


def index_note(
    db: Session,
    *,
    rel_path: str,
    text_content: str,
    findings: list[SecretFinding],
    file_mtime: datetime | None,
    embedder: EmbeddingProvider | None,
    resolver: LinkResolver | None = None,
) -> MemoryNote:
    """Memasukkan / memperbarui satu catatan di indeks.

    Catatan yang berisi rahasia tetap tercatat (agar terlihat di Brain Health) tetapi isinya TIDAK
    disimpan di indeks, tidak diberi embedding, dan tidak pernah masuk Context Builder.
    """
    parsed = parse_note(text_content)
    fm = parsed.frontmatter
    has_secrets = bool(findings)
    body = "" if has_secrets else parsed.body
    note = db.scalar(select(MemoryNote).where(MemoryNote.path == rel_path))
    if note is None:
        note = MemoryNote(path=rel_path)
        db.add(note)

    note.note_id = _short(fm.get("id"), 64)
    note.title = extract_title(fm, parsed.body, rel_path)
    note_type = _short(fm.get("type"), 32)
    note.note_type = note_type.split("|")[0].strip() if note_type else default_type_for(rel_path)
    note.mission = _short(fm.get("mission"), 128)
    note.agent = _short(fm.get("agent"), 128)
    note.status = _short(fm.get("status"), 32)
    note.source = _short(fm.get("source"), 32)
    trust = _short(fm.get("trust"), 16)
    note.trust = trust if trust in ("verified", "unverified") else "unverified"
    note.locked = as_bool(fm.get("locked", False))
    note.pinned = as_bool(fm.get("pinned", False))
    note.tags = [t[:64] for t in as_tag_list(fm.get("tags"))]
    note.frontmatter = {} if has_secrets else fm
    note.frontmatter_error = _short(parsed.frontmatter_error, 300)
    note.body = body
    note.content_hash = content_hash(text_content)
    note.size_bytes = len(text_content.encode("utf-8"))
    note.secret_findings = [f.as_dict() for f in findings]
    note.file_mtime = file_mtime
    note.note_created = _short(fm.get("created"), 40)
    note.note_updated = _short(fm.get("updated"), 40)
    note.indexed_at = datetime.now(UTC)
    db.flush()

    db.execute(
        text(
            "UPDATE memory_notes SET search_vector = "
            "setweight(to_tsvector(CAST(:cfg AS regconfig), coalesce(title, '')), 'A') || "
            "setweight(to_tsvector(CAST(:cfg AS regconfig), :path_words), 'B') || "
            "setweight(to_tsvector(CAST(:cfg AS regconfig), "
            "coalesce(array_to_string(tags, ' '), '')), 'B') || "
            "setweight(to_tsvector(CAST(:cfg AS regconfig), coalesce(body, '')), 'C') "
            "WHERE id = :id"
        ),
        {"cfg": _TS_CONFIG, "path_words": re.sub(r"[/_\-.]", " ", rel_path), "id": note.id},
    )

    # tautan
    db.execute(delete(MemoryLink).where(MemoryLink.source_note_id == note.id))
    if not has_secrets:
        resolver = resolver or LinkResolver(all_note_paths(db))
        rows: list[MemoryLink] = []
        seen: set[tuple[str, str]] = set()
        for link in parse_wikilinks(parsed.body):
            key = (link.target, "body")
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                MemoryLink(
                    source_note_id=note.id,
                    target_raw=link.target[:300],
                    target_path=resolver.resolve(link.target, rel_path),
                    heading=_short(link.heading, 300),
                    alias=_short(link.alias, 300),
                    origin="body",
                )
            )
        for target in link_targets_from_frontmatter(fm.get("links")):
            key = (target, "frontmatter")
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                MemoryLink(
                    source_note_id=note.id,
                    target_raw=target[:300],
                    target_path=resolver.resolve(target, rel_path),
                    origin="frontmatter",
                )
            )
        db.add_all(rows)

    # embedding
    db.execute(delete(MemoryEmbedding).where(MemoryEmbedding.note_id == note.id))
    if embedder is not None and not has_secrets:
        embed_note(db, note, embedder)
    db.flush()
    return note


def embed_note(db: Session, note: MemoryNote, embedder: EmbeddingProvider) -> int:
    db.execute(
        delete(MemoryEmbedding).where(
            MemoryEmbedding.note_id == note.id, MemoryEmbedding.embedding_model == embedder.model
        )
    )
    chunks = chunk_text(f"{note.title}\n\n{note.body}")
    if not chunks:
        return 0
    vectors = embedder.embed(chunks)
    db.add_all(
        MemoryEmbedding(
            note_id=note.id,
            chunk_index=i,
            chunk_text=chunk,
            content_hash=note.content_hash,
            embedding_model=embedder.model,
            dimensions=embedder.dimensions,
            embedding=vector,
        )
        for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    )
    return len(chunks)


def remove_note(db: Session, rel_path: str) -> bool:
    result = db.execute(delete(MemoryNote).where(MemoryNote.path == rel_path))
    return bool(result.rowcount)  # type: ignore[attr-defined]


def relink_all(db: Session) -> int:
    """Menyelesaikan ulang target semua tautan (setelah catatan ditambah/dihapus).

    Mengembalikan jumlah tautan yang berubah.
    """
    resolver = LinkResolver(all_note_paths(db))
    changed = 0
    rows = db.execute(
        select(MemoryLink, MemoryNote.path).join(MemoryNote, MemoryLink.source_note_id == MemoryNote.id)
    ).all()
    for link, source_path in rows:
        target = resolver.resolve(link.target_raw, source_path)
        if target != link.target_path:
            link.target_path = target
            changed += 1
    db.flush()
    return changed


def reindex_embeddings(db: Session, embedder: EmbeddingProvider, batch: int = 50) -> int:
    """Membuat embedding untuk catatan yang belum punya vector model saat ini atau isinya berubah.

    Dijalankan bertahap (per batch) agar pergantian model embedding tidak memblokir aplikasi;
    pencarian keyword tetap berfungsi selama proses berjalan.
    """
    current = (
        select(MemoryEmbedding.note_id)
        .where(
            current_space(embedder),
            MemoryEmbedding.content_hash == MemoryNote.content_hash,
            MemoryEmbedding.note_id == MemoryNote.id,
        )
        .exists()
    )
    pending = db.scalars(
        select(MemoryNote)
        .where(func.jsonb_array_length(MemoryNote.secret_findings) == 0, ~current)
        .order_by(MemoryNote.path)
        .limit(batch)
    ).all()
    for note in pending:
        embed_note(db, note, embedder)
    db.flush()
    return len(pending)


def remove_stale_embedding_models(db: Session, embedder: EmbeddingProvider) -> int:
    """Menghapus vector model/dimensi lama setelah semua catatan punya vector model saat ini."""
    missing = db.scalar(
        select(func.count())
        .select_from(MemoryNote)
        .where(
            func.jsonb_array_length(MemoryNote.secret_findings) == 0,
            ~select(MemoryEmbedding.id)
            .where(MemoryEmbedding.note_id == MemoryNote.id, current_space(embedder))
            .exists(),
        )
    )
    if missing:
        return 0
    result = db.execute(delete(MemoryEmbedding).where(not_(current_space(embedder))))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------- search


@dataclass
class SearchHit:
    path: str
    title: str
    note_type: str
    mission: str | None
    trust: str
    score: float
    snippet: str
    match: str  # keyword | semantic | hybrid


@dataclass
class SearchFilters:
    note_type: str | None = None
    mission: str | None = None
    agent: str | None = None
    tag: str | None = None


def _apply_filters(stmt: Any, filters: SearchFilters | None) -> Any:
    if not filters:
        return stmt
    if filters.note_type:
        stmt = stmt.where(MemoryNote.note_type == filters.note_type)
    if filters.mission:
        stmt = stmt.where(MemoryNote.mission == filters.mission)
    if filters.agent:
        stmt = stmt.where(MemoryNote.agent == filters.agent)
    if filters.tag:
        stmt = stmt.where(MemoryNote.tags.any(filters.tag))
    return stmt


def build_prefix_tsquery(query: str) -> str | None:
    tokens = [t.lower() for t in _QUERY_TOKEN_RE.findall(query)][:12]
    if not tokens:
        return None
    return " & ".join(f"{t}:*" for t in tokens)


def keyword_search(
    db: Session, query: str, limit: int = 20, filters: SearchFilters | None = None
) -> list[SearchHit]:
    tsquery_text = build_prefix_tsquery(query)
    if not tsquery_text:
        return []
    tsq = func.to_tsquery(text("CAST('simple' AS regconfig)"), tsquery_text)
    score = func.ts_rank_cd(MemoryNote.search_vector, tsq).label("score")
    headline = func.ts_headline(
        text("CAST('simple' AS regconfig)"),
        func.left(MemoryNote.body, 20000),
        tsq,
        f"MaxWords=35, MinWords=12, MaxFragments=2, FragmentDelimiter= … , "
        f"StartSel={HIGHLIGHT_START}, StopSel={HIGHLIGHT_END}",
    ).label("snippet")
    stmt = (
        select(
            MemoryNote.path,
            MemoryNote.title,
            MemoryNote.note_type,
            MemoryNote.mission,
            MemoryNote.trust,
            score,
            headline,
        )
        .where(MemoryNote.search_vector.op("@@")(tsq))
        .order_by(score.desc(), MemoryNote.path)
        .limit(max(1, min(limit, 100)))
    )
    stmt = _apply_filters(stmt, filters)
    return [
        SearchHit(
            r.path, r.title, r.note_type, r.mission, r.trust, float(r.score), r.snippet or "", "keyword"
        )
        for r in db.execute(stmt)
    ]


def semantic_search(
    db: Session,
    query: str,
    embedder: EmbeddingProvider,
    limit: int = 20,
    filters: SearchFilters | None = None,
) -> list[SearchHit]:
    if not query.strip():
        return []
    vector = embedder.embed([query])[0]
    if not any(vector):
        return []
    distance = MemoryEmbedding.embedding.cosine_distance(vector).label("distance")
    stmt = (
        select(
            MemoryNote.path,
            MemoryNote.title,
            MemoryNote.note_type,
            MemoryNote.mission,
            MemoryNote.trust,
            MemoryEmbedding.chunk_text,
            distance,
        )
        .join(MemoryNote, MemoryEmbedding.note_id == MemoryNote.id)
        .where(current_space(embedder))
        .order_by(distance)
        .limit(max(1, min(limit, 100)) * 5)
    )
    stmt = _apply_filters(stmt, filters)
    best: dict[str, SearchHit] = {}
    for row in db.execute(stmt):
        similarity = 1.0 - float(row.distance)
        if similarity < MIN_SEMANTIC_SIMILARITY:
            continue
        if row.path not in best:
            snippet = row.chunk_text.strip().replace("\n", " ")
            best[row.path] = SearchHit(
                row.path,
                row.title,
                row.note_type,
                row.mission,
                row.trust,
                round(similarity, 4),
                snippet[:280] + ("…" if len(snippet) > 280 else ""),
                "semantic",
            )
    return list(best.values())[:limit]


def hybrid_search(
    db: Session,
    query: str,
    embedder: EmbeddingProvider | None,
    limit: int = 20,
    filters: SearchFilters | None = None,
) -> list[SearchHit]:
    """Reciprocal Rank Fusion dari hasil keyword + semantik."""
    keyword = keyword_search(db, query, limit * 2, filters)
    semantic = semantic_search(db, query, embedder, limit * 2, filters) if embedder else []
    k = 60.0
    scores: dict[str, float] = {}
    hits: dict[str, SearchHit] = {}
    for results in (keyword, semantic):
        for rank, hit in enumerate(results):
            scores[hit.path] = scores.get(hit.path, 0.0) + 1.0 / (k + rank + 1)
            if hit.path not in hits or (hits[hit.path].match == "semantic" and hit.match == "keyword"):
                hits[hit.path] = hit
    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
    top = ordered[0][1] if ordered else 1.0
    result: list[SearchHit] = []
    for path, score in ordered:
        hit = hits[path]
        result.append(
            SearchHit(
                hit.path,
                hit.title,
                hit.note_type,
                hit.mission,
                hit.trust,
                round(score / top, 4),
                hit.snippet,
                "hybrid",
            )
        )
    return result


def backlinks(db: Session, rel_path: str) -> list[tuple[str, str]]:
    rows = db.execute(
        select(MemoryNote.path, MemoryNote.title)
        .join(MemoryLink, MemoryLink.source_note_id == MemoryNote.id)
        .where(MemoryLink.target_path == rel_path, MemoryNote.path != rel_path)
        .distinct()
        .order_by(MemoryNote.path)
    ).all()
    return [(r.path, r.title) for r in rows]
