"""BRAIN: indeks catatan vault.

File Markdown di vault = sumber kebenaran. Tabel ini hanya indeks (metadata, tautan, full-text,
embedding) yang selalu dapat dibangun ulang dari vault.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MemoryNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "memory_notes"
    __table_args__ = (
        UniqueConstraint("path", name="uq_memory_notes_path"),
        Index("ix_memory_notes_type", "note_type"),
        Index("ix_memory_notes_mission", "mission"),
        Index("ix_memory_notes_agent", "agent"),
        Index("ix_memory_notes_content_hash", "content_hash"),
        Index("ix_memory_notes_tags", "tags", postgresql_using="gin"),
        Index("ix_memory_notes_search", "search_vector", postgresql_using="gin"),
    )

    path: Mapped[str] = mapped_column(String(255), nullable=False)
    note_id: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    note_type: Mapped[str] = mapped_column(String(32), nullable=False, default="note")
    mission: Mapped[str | None] = mapped_column(String(128))
    agent: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str | None] = mapped_column(String(32))
    source: Mapped[str | None] = mapped_column(String(32))
    trust: Mapped[str] = mapped_column(String(16), nullable=False, default="unverified")
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, default=list)
    frontmatter: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    frontmatter_error: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    secret_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    file_mtime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note_created: Mapped[str | None] = mapped_column(String(40))
    note_updated: Mapped[str | None] = mapped_column(String(40))
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    links: Mapped[list[MemoryLink]] = relationship(
        back_populates="source", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def has_secrets(self) -> bool:
        return bool(self.secret_findings)


class MemoryLink(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "memory_links"
    __table_args__ = (
        Index("ix_memory_links_source", "source_note_id"),
        Index("ix_memory_links_target_path", "target_path"),
    )

    source_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memory_notes.id", ondelete="CASCADE"), nullable=False
    )
    target_raw: Mapped[str] = mapped_column(String(300), nullable=False)
    target_path: Mapped[str | None] = mapped_column(String(255))
    heading: Mapped[str | None] = mapped_column(String(300))
    alias: Mapped[str | None] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="body")

    source: Mapped[MemoryNote] = relationship(back_populates="links")


class MemoryEmbedding(UUIDPrimaryKeyMixin, Base):
    """Embedding per potongan catatan. `embedding_model` disimpan per vector (re-index saat model berganti).

    Kolom vector tanpa dimensi tetap agar model dengan dimensi berbeda dapat hidup berdampingan
    selama re-index. Index ANN (HNSW) per model ditambahkan saat vault besar (Phase 10).
    """

    __tablename__ = "memory_embeddings"
    __table_args__ = (
        UniqueConstraint("note_id", "embedding_model", "chunk_index", name="uq_memory_embeddings_chunk"),
        Index("ix_memory_embeddings_model", "embedding_model"),
    )

    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memory_notes.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[Any] = mapped_column(Vector(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ContextSnapshot(UUIDPrimaryKeyMixin, Base):
    """Konteks persis yang disusun Context Builder (untuk Context Inspector / Agent Mind View)."""

    __tablename__ = "context_snapshots"
    __table_args__ = (
        Index("ix_context_snapshots_created_at", "created_at"),
        Index("ix_context_snapshots_agent", "agent"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False, default="preview")
    agent: Mapped[str | None] = mapped_column(String(128))
    mission: Mapped[str | None] = mapped_column(String(128))
    task_path: Mapped[str | None] = mapped_column(String(255))
    provider: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    token_budget: Mapped[int] = mapped_column(Integer, nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False)
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    content: Mapped[str] = mapped_column(Text, nullable=False)
