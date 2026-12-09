"""Unit test Brain: path, frontmatter, wikilink, secret scanner, embedding mock, chunking, Git vault."""

from __future__ import annotations

from pathlib import Path

import pytest

from brain_engine.indexer.chunking import chunk_text, estimate_tokens, truncate_to_tokens
from brain_engine.security.secret_scanner import scan_text
from brain_engine.vault.notes import (
    FrontmatterError,
    NotePathError,
    extract_title,
    normalize_note_path,
    parse_note,
    resolve_in_vault,
    serialize_note,
)
from brain_engine.vault.wikilinks import LinkResolver, parse_wikilinks
from brain_engine.versioning.git_vault import VaultGit, git_available
from integrations.embeddings.provider import EmbeddingNotAvailable, MockHashEmbedding, get_embedding_provider

# ---------------------------------------------------------------- path


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("03-knowledge/piramida.md", "03-knowledge/piramida.md"),
        ("03-knowledge\\sub\\a.md", "03-knowledge/sub/a.md"),
        ("./04-decisions//adr-1.md", "04-decisions/adr-1.md"),
    ],
)
def test_note_path_normalized(raw: str, expected: str) -> None:
    assert normalize_note_path(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "../etc/passwd.md",
        "03-knowledge/../../x.md",
        "/abs/03-knowledge/a.md",
        "C:/Users/a.md",
        ".git/config.md",
        "03-knowledge/.obsidian/x.md",
        "03-knowledge/a.txt",
        "random-folder/a.md",
        "a.md",
        "03-knowledge/con.md",
        "03-knowledge/bad:name.md",
        "03-knowledge/folder./a.md",
    ],
)
def test_note_path_rejected(raw: str) -> None:
    with pytest.raises(NotePathError):
        normalize_note_path(raw)


def test_resolve_rejects_symlink_escape(tmp_path: Path) -> None:
    vault = tmp_path / "brain"
    (vault / "03-knowledge").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (vault / "03-knowledge" / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(NotePathError):
        resolve_in_vault(vault, "03-knowledge/link/secret.md")


# ---------------------------------------------------------------- frontmatter


def test_parse_and_serialize_roundtrip() -> None:
    text = (
        "---\nid: mem_1\ntype: knowledge\ntags: [a, b]\n"
        "created: 2026-12-05T10:00:00+08:00\n---\n# Judul\n\nIsi."
    )
    parsed = parse_note(text)
    assert parsed.has_frontmatter and parsed.frontmatter["type"] == "knowledge"
    assert parsed.frontmatter["created"].startswith("2026-12-05T10:00:00")  # datetime -> string ISO
    assert parsed.body.strip().startswith("# Judul")
    again = parse_note(serialize_note(parsed.frontmatter, parsed.body))
    assert again.frontmatter == parsed.frontmatter and again.body.strip() == parsed.body.strip()


def test_parse_without_frontmatter_and_invalid_yaml() -> None:
    assert parse_note("# Hanya isi").has_frontmatter is False
    broken = "---\ntitle: [tidak ditutup\n---\nisi"
    assert parse_note(broken).frontmatter_error
    with pytest.raises(FrontmatterError):
        parse_note(broken, strict=True)
    with pytest.raises(FrontmatterError):
        parse_note("---\n- list\n---\nisi", strict=True)


def test_extract_title_priority() -> None:
    assert extract_title({"title": "Dari FM"}, "# Heading", "x/a.md") == "Dari FM"
    assert extract_title({}, "teks\n# Heading Satu\n", "x/a.md") == "Heading Satu"
    assert extract_title({}, "tanpa heading", "03-knowledge/nama-file.md") == "nama-file"


# ---------------------------------------------------------------- wikilinks


def test_wikilink_parsing() -> None:
    text = (
        "Lihat [[mission]], [[03-knowledge/topik|Topik]], [[catatan#Bagian]] dan ![[gambar]].\n"
        "```\n[[di-dalam-kode]]\n```\nInline `[[juga-kode]]` dan [[mission]] lagi."
    )
    links = parse_wikilinks(text)
    targets = [link.target for link in links]
    assert targets == ["mission", "03-knowledge/topik", "catatan", "gambar"]
    assert links[1].alias == "Topik" and links[2].heading == "Bagian" and links[3].embed


def test_link_resolver_obsidian_rules() -> None:
    resolver = LinkResolver(
        [
            "01-missions/content/mission.md",
            "01-missions/startup/mission.md",
            "03-knowledge/piramida.md",
            "03-knowledge/sejarah/piramida.md",
        ]
    )
    assert resolver.resolve("Piramida") == "03-knowledge/piramida.md"  # path terpendek, tak peka huruf
    assert resolver.resolve("03-knowledge/sejarah/piramida") == "03-knowledge/sejarah/piramida.md"
    assert resolver.resolve("mission", "01-missions/startup/plan.md") == "01-missions/startup/mission.md"
    assert resolver.resolve("sejarah/piramida") == "03-knowledge/sejarah/piramida.md"
    assert resolver.resolve("tidak-ada") is None


# ---------------------------------------------------------------- secret scanner


@pytest.mark.parametrize(
    "line,kind",
    [
        ("kunci: sk-proj-" + "a1B2" * 10, "openai_api_key"),
        ("sk-ant-api03-" + "x" * 40, "anthropic_api_key"),
        ("token github ghp_" + "A" * 36, "github_token"),
        ("AKIA" + "ABCDEFGHIJKLMNOP", "aws_access_key"),
        ("AIza" + "S" * 35, "google_api_key"),
        ("-----BEGIN RSA PRIVATE KEY-----", "private_key"),
        ("Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456", "bearer_token"),
        ("postgres://user:sup3rpass@db.example.com/x", "credential_in_url"),
        ("YOUTUBE_API_KEY=Zx81kLmn0PqRsT", "assigned_secret"),
        ("password: Rahasia-Banget-123", "assigned_secret"),
    ],
)
def test_secret_scanner_detects(line: str, kind: str) -> None:
    findings = scan_text(f"baris aman\n{line}\n")
    assert any(f.kind == kind and f.line == 2 for f in findings), findings


@pytest.mark.parametrize(
    "text",
    [
        "Kami membahas password policy minimal 12 karakter.",
        "API_KEY=your_api_key_here",
        "token: <isi-di-settings>",
        "AI_API_KEY=${AI_API_KEY}",
        "Desain token warna dan secret sauce resep kopi.",
        "password: ********",
    ],
)
def test_secret_scanner_ignores_normal_text_and_placeholders(text: str) -> None:
    assert scan_text(text) == []


def test_secret_scanner_known_values_and_no_value_leak() -> None:
    findings = scan_text("isi: nilai-rahasia-aplikasi-123", known_secrets=["nilai-rahasia-aplikasi-123"])
    assert findings and findings[0].kind == "known_secret"
    assert "nilai-rahasia" not in str([f.as_dict() for f in findings])


# ---------------------------------------------------------------- embedding & chunking


def test_mock_embedding_deterministic_and_similarity() -> None:
    emb = MockHashEmbedding()
    a, b, c = emb.embed(
        ["sejarah piramida mesir kuno", "piramida mesir dibangun", "resep kopi susu gula aren"]
    )
    assert emb.embed(["sejarah piramida mesir kuno"])[0] == a
    assert len(a) == emb.dimensions and abs(sum(v * v for v in a) - 1) < 1e-9

    def cos(x: list[float], y: list[float]) -> float:
        return sum(i * j for i, j in zip(x, y, strict=True))

    assert cos(a, b) > cos(a, c)
    assert emb.model.startswith("mock")


def test_embedding_provider_registry() -> None:
    assert get_embedding_provider("mock", "").model == "mock-hash-v1"
    assert get_embedding_provider("mock", "v2").model == "mock-v2"
    with pytest.raises(EmbeddingNotAvailable):
        get_embedding_provider("openai", "text-embedding-3-small")


def test_chunking_and_token_estimate() -> None:
    text = "\n\n".join(f"Paragraf {i} " + "kata " * 50 for i in range(10))
    chunks = chunk_text(text, max_chars=600)
    assert all(len(c) <= 600 for c in chunks) and len(chunks) > 1
    assert "Paragraf 9" in chunks[-1]
    assert estimate_tokens("abcd" * 10) == 10
    cut, truncated = truncate_to_tokens("x" * 1000, 50)
    assert truncated and len(cut) < 260


# ---------------------------------------------------------------- git vault


@pytest.mark.skipif(not git_available(), reason="git tidak terpasang")
def test_vault_git_commit_history_show(tmp_path: Path) -> None:
    vault = tmp_path / "brain"
    (vault / "03-knowledge").mkdir(parents=True)
    git = VaultGit(vault)
    assert git.init() is True and git.init() is False
    note = vault / "03-knowledge" / "a.md"
    note.write_text("versi 1\n", encoding="utf-8")
    first = git.commit_paths(["03-knowledge/a.md"], "buat a", ("boss (manager)", "boss@manager.aicos.local"))
    note.write_text("versi 2\n", encoding="utf-8")
    second = git.commit_paths(["03-knowledge/a.md"], "ubah a", ("boss (manager)", "boss@manager.aicos.local"))
    assert first and second and first != second
    assert git.commit_paths(["03-knowledge/a.md"], "tanpa perubahan", ("x", "x@x")) is None
    history = git.history("03-knowledge/a.md")
    assert [h.message for h in history] == ["ubah a", "buat a"]
    assert history[0].author == "boss (manager)"
    assert git.show_file(first, "03-knowledge/a.md") == "versi 1\n"
    assert "+versi 2" in git.diff_of_commit(second, "03-knowledge/a.md")
    assert (vault / ".gitignore").exists() and git.uncommitted_count() == 0


@pytest.mark.skipif(not git_available(), reason="git tidak terpasang")
def test_vault_git_waits_for_lock_held_by_other_process(tmp_path: Path) -> None:
    """API & worker menulis vault yang sama: lock Git sementara proses lain tidak menggagalkan commit."""
    import threading

    vault = tmp_path / "brain"
    (vault / "03-knowledge").mkdir(parents=True)
    git = VaultGit(vault)
    git.init()
    (vault / "03-knowledge" / "a.md").write_text("isi\n", encoding="utf-8")
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    threading.Timer(0.3, lock.unlink).start()  # "proses lain" selesai sebentar lagi
    assert git.commit_paths(["03-knowledge/a.md"], "buat a", ("boss (manager)", "boss@manager.aicos.local"))
    assert not lock.exists()
