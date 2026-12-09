# ruff: noqa: F811 — fixture `queue` diimpor dari test_orchestration
"""Phase 7: Content Factory — riset, cek fakta, naskah, TTS, visual, subtitle, render FFmpeg, QC, metadata,
Content & Asset Library (URL media bertanda tangan + Range)."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.content import metadata as md
from ai_engine.content import qc
from ai_engine.content.subtitles import build_cues, coverage_matches, to_ass, to_srt
from ai_engine.content.writer import MAX_SECONDS, fact_check, research, word_count, write_script
from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import ArtifactVersion, MediaAsset, Task, TaskRun
from backend.app.services import content as content_service
from backend.app.services.brain.service import BrainService
from backend.tests.conftest import auth
from backend.tests.test_orchestration import drain, queue, running_mission  # noqa: F401 — fixture
from integrations.media import ffmpeg, pipeline, tts

API = "/api/v1"
HAS_FFMPEG = ffmpeg.find_tools() is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="FFmpeg tidak terpasang")

FACTS = [
    {
        "claim": "Borobudur dibangun pada abad ke-8 dan ke-9 pada masa Dinasti Syailendra.",
        "source_url": "https://whc.unesco.org/en/list/592/",
        "source_title": "UNESCO",
    },
    {
        "claim": "Candi ini memiliki 504 arca Buddha dan 72 stupa berlubang.",
        "source_url": "https://whc.unesco.org/en/list/592/",
        "source_title": "UNESCO",
    },
    {
        "claim": "Borobudur menjadi Situs Warisan Dunia UNESCO pada tahun 1991.",
        "source_url": "https://whc.unesco.org/en/list/592/",
    },
]
BRIEF = {"title": "Rahasia Candi Borobudur", "topic": "Candi Borobudur", "facts": FACTS}


# ---------------------------------------------------------------------------- fungsi murni


def checked_claims(brief: dict[str, Any]) -> tuple[list[Any], list[Any]]:
    sources, claims = research(brief)
    return sources, fact_check(sources, claims)


def test_fact_check_only_sourced_claims_and_script_never_invents_facts() -> None:
    brief = {
        **BRIEF,
        "facts": [*FACTS, {"claim": "Konon ada lorong rahasia di bawah candi.", "important": False}],
    }
    _, claims = checked_claims(brief)
    status = {c["key"]: c["status"] for c in claims}
    assert status == {"C1": "verified", "C2": "verified", "C3": "verified", "C4": "unverified"}
    assert all(c["method"] == "manager_source" and c["confidence"] < 0.8 for c in claims[:3])
    script = write_script(brief, claims)
    assert script["mock"] and script["writer"].startswith("mock")
    assert script["claims_used"] == ["C1", "C2", "C3"]  # klaim tanpa sumber tidak masuk naskah
    narration = " ".join(s["narration"] for s in script["scenes"])
    assert "lorong rahasia" not in narration
    assert script["scenes"][0]["kind"] == "hook" and script["scenes"][-1]["kind"] == "cta"
    assert script["word_count"] <= 92


def test_script_pads_short_briefs_and_trims_long_ones() -> None:
    tiny = {**BRIEF, "facts": [{"claim": "Borobudur ada di Magelang.", "source_url": "https://x.id"}]}
    _, one = checked_claims(tiny)
    short = write_script(tiny, one)
    assert any(s["kind"] == "context" for s in short["scenes"])  # pengantar tanpa klaim baru
    long_facts = [
        {
            "claim": f"Fakta panjang nomor {i} " + "tentang candi dan relief sejarah " * 6,
            "source_url": "https://x.id",
        }
        for i in range(8)
    ]
    _, many = checked_claims({**BRIEF, "facts": long_facts})
    long = write_script({**BRIEF, "facts": long_facts}, many)
    facts = [s for s in long["scenes"] if s["kind"] == "fact"]
    assert 1 <= len(facts) <= 4 and long["word_count"] <= 92 + word_count(facts[0]["narration"])
    # Hook & CTA menyebut jumlah fakta yang benar-benar tampil (bukan jumlah sebelum dipangkas).
    assert f"{len(facts)} fakta" in long["hook"] and f"{len(facts)} fakta" in long["cta"]
    trimmed = [
        {"claim": f"Klaim nomor {i} " + "tentang relief candi " * 5, "source_url": "https://x.id"}
        for i in range(4)
    ]
    _, four = checked_claims({**BRIEF, "facts": trimmed})
    sc = write_script({**BRIEF, "facts": trimmed}, four)
    n = sum(1 for s in sc["scenes"] if s["kind"] == "fact")
    assert n < 4 and sc["hook"].startswith(f"Tahukah kamu {n} fakta") and sc["word_count"] <= 92


def test_subtitles_follow_narration_and_audio_timing() -> None:
    _, claims = checked_claims(BRIEF)
    script = write_script(BRIEF, claims)
    timings = [{"start": i * 6.0, "speech": 5.0} for i in range(len(script["scenes"]))]
    cues = build_cues(script["scenes"], timings)
    assert coverage_matches(script["scenes"], cues)
    assert all(c["end"] > c["start"] for c in cues) and cues[-1]["end"] <= timings[-1]["start"] + 5.001
    assert all(len(c["text"]) <= 40 for c in cues)
    srt = to_srt(cues)
    assert srt.startswith("1\n00:00:00,000 --> ") and "-->" in srt
    assert (
        "PlayResX: 1080" in to_ass(cues)
        and "{" not in to_ass([{"start": 0, "end": 1, "text": "a{b}"}]).split("[Events]")[1]
    )
    broken = [dict(cues[0], text="teks lain"), *cues[1:]]
    assert not coverage_matches(script["scenes"], broken)


def test_metadata_per_platform_respects_limits_and_hash_is_stable() -> None:
    sources, claims = checked_claims(BRIEF)
    script = write_script(BRIEF, claims)
    meta = md.build_metadata(script, sources)
    assert set(meta["platforms"]) == set(md.PLATFORMS) and meta["mock"]
    assert md.validate_metadata(meta["platforms"]) == []
    assert "#Shorts" in meta["platforms"]["youtube_shorts"]["hashtags"]
    assert "whc.unesco.org" in meta["platforms"]["tiktok"]["caption"]  # sumber dicantumkan
    assert meta["hash"] == md.metadata_hash(meta["platforms"])
    changed = {**meta["platforms"], "tiktok": {**meta["platforms"]["tiktok"], "caption": "lain"}}
    assert md.metadata_hash(changed) != meta["hash"]
    too_long = {"youtube_shorts": {**meta["platforms"]["youtube_shorts"], "title": "x" * 101}}
    assert md.validate_metadata(too_long)


def good_measurements(script: dict[str, Any], claims: list[Any]) -> dict[str, Any]:
    return {
        "probe": {
            "has_video": True,
            "has_audio": True,
            "video_codec": "h264",
            "audio_codec": "aac",
            "pix_fmt": "yuv420p",
            "width": 1080,
            "height": 1920,
            "fps": 30.0,
            "duration": 45.0,
            "decode_errors": "",
        },
        "audio": {"mean_volume": -20.0, "max_volume": -2.0, "provider": "eSpeak NG", "mock": False},
        "visual": {"black_ratio": 0.0, "procedural": True},
        "subtitle": {"cue_count": 20, "matches": True, "last_end": 44.0},
        "script": script,
        "facts": {"claims": claims, "used_keys": script["claims_used"]},
        "assets": [
            {"kind": "voice", "license": "owned-tts"},
            {"kind": "visual", "license": "owned-procedural"},
        ],
    }


def test_qc_weights_pass_threshold_and_hard_fails() -> None:
    _, claims = checked_claims(BRIEF)
    script = write_script(BRIEF, claims)
    assert sum(qc.WEIGHTS.values()) == 100
    good = qc.evaluate(good_measurements(script, claims))
    assert good["passed"] and good["total"] >= 85 and not good["hard_fails"]

    def fails(mutate: Any) -> dict[str, Any]:
        m = good_measurements(script, claims)
        mutate(m)
        return qc.evaluate(m)

    cases = {
        "rights": lambda m: m["assets"].append({"kind": "music", "license": ""}),
        "silent": lambda m: m["audio"].update(mean_volume=-91.0),
        "subtitle": lambda m: m["subtitle"].update(matches=False),
        "broken": lambda m: m["probe"].update(has_audio=False),
        "unverified-used": lambda m: m["facts"].update(used_keys=["C9"]),
        "no-facts": lambda m: m["facts"].update(used_keys=[]),
        "important": lambda m: m["facts"]["claims"].append(
            {"key": "C9", "text": "Klaim penting", "important": True, "status": "unverified"}
        ),
    }
    for name, mutate in cases.items():
        result = fails(mutate)
        assert result["hard_fail"] and not result["passed"], name
    mock_voice = fails(lambda m: m["audio"].update(mock=True))
    assert any("MOCK" in f["message"] for f in mock_voice["findings"])
    assert mock_voice["scores"]["audio"] <= 50
    too_long = fails(lambda m: m["probe"].update(duration=MAX_SECONDS + 5))
    assert too_long["scores"]["technical"] < 100


def test_media_signature_is_per_file_and_expires() -> None:
    settings = get_settings()
    asset = uuid.uuid4()
    sig, _ = content_service.sign_media(settings, asset)
    assert content_service.verify_media(settings, asset, sig)
    assert not content_service.verify_media(settings, uuid.uuid4(), sig)  # file lain
    assert not content_service.verify_media(settings, asset, sig[:-2] + "xx")
    old, _ = content_service.sign_media(settings, asset, now=time.time() - 10 * 86400)
    assert not content_service.verify_media(settings, asset, old)


def test_tts_resolution_is_honest() -> None:
    assert tts.resolve("mock").mock
    with pytest.raises(ffmpeg.MediaToolMissing):
        tts.resolve("piper", piper_model="/tidak/ada.onnx")
    with pytest.raises(ffmpeg.MediaToolMissing):
        tts.resolve("suara-ajaib")
    auto = tts.resolve("auto")
    assert auto.provider in ("piper", "espeak", "mock") and auto.mock == (auto.provider == "mock")


# ---------------------------------------------------------------------------- produksi nyata


@pytest.fixture()
def fast_render(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER_PRESET", "ultrafast")
    get_settings.cache_clear()


def create(client: TestClient, token: str, mission_id: str, **overrides: Any) -> Any:
    body: dict[str, Any] = {"title": "Rahasia Candi Borobudur", "topic": "Candi Borobudur", "facts": FACTS}
    body.update(overrides)
    return client.post(f"{API}/missions/{mission_id}/content", headers=auth(token), json=body)


def detail(client: TestClient, token: str, artifact_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/content/{artifact_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


@needs_ffmpeg
def test_full_production_renders_real_video_ready_for_review(
    db_client: TestClient,
    manager_token: str,
    queue: list[uuid.UUID],
    fast_render: None,  # noqa: F811
) -> None:
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    response = create(db_client, manager_token, mission["id"])
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "producing" and created["stages_total"] == len(
        content_service.PRODUCTION_STAGES
    )
    assert [s["stage"] for s in created["stages"]] == list(content_service.PRODUCTION_STAGES)
    assert {s["run_status"] for s in created["stages"][1:]} == {None}  # tahap berikutnya menunggu urutan
    results = drain(queue)
    assert results.count("succeeded") == len(content_service.PRODUCTION_STAGES), results

    item = detail(db_client, manager_token, created["id"])
    assert item["status"] == "ready_for_review", item["version"]
    version = item["version"]
    assert version["qc_passed"] and version["qc_score"] >= 85
    assert 30 <= version["duration_seconds"] <= 60
    assert len(version["video_sha256"]) == 64 and len(version["metadata_hash"]) == 64
    assert item["storage_dir"].startswith(f"storage/videos/{mission['slug']}/")
    kinds = {a["kind"] for a in item["assets"]}
    assert {"video", "preview", "voice", "visual", "thumbnail", "subtitle_srt", "script", "metadata"} <= kinds
    assert all(a["license"] in qc.ALLOWED_LICENSES for a in item["assets"])
    assert item["quality"]["scores"]["technical"] == 100 and not item["quality"]["hard_fails"]
    assert item["claims"] and all(c["status"] == "verified" for c in item["claims"])
    assert set(item["platform_metadata"]["platforms"]) == set(md.PLATFORMS)

    settings = get_settings()
    root = settings.storage_root
    video = next(a for a in item["assets"] if a["kind"] == "video")
    video_path = root / video["path"].removeprefix("storage/")
    assert pipeline.sha256_file(video_path) == version["video_sha256"] == video["sha256"]
    probe = ffmpeg.probe(ffmpeg.require_tools(), video_path)
    assert (probe["width"], probe["height"], probe["fps"]) == (1080, 1920, 30.0)
    assert (probe["video_codec"], probe["audio_codec"]) == ("h264", "aac")
    for folder in ("audio", "images", "subtitles"):
        assert any((video_path.parent / folder).iterdir())

    # Brain: brief + hasil QC ditulis
    with get_session_factory()() as db:
        note = BrainService(settings).read_note(
            db, f"01-missions/{mission['slug']}/content/{created['slug']}.md"
        )
        assert "QC LULUS" in note.content and version["video_sha256"] in note.content
        runs = list(db.scalars(select(TaskRun).join(Task).where(Task.artifact_version_id.is_not(None))))
        assert all(any(s["key"] == "produce" for s in r.steps) for r in runs)

    # Library + pemutar: URL bertanda tangan, Range, unduh
    listing = db_client.get(f"{API}/content", headers=auth(manager_token)).json()
    assert [x["id"] for x in listing] == [created["id"]] and listing[0]["video_asset_id"]
    signed = db_client.get(f"{API}/content/assets/{video['id']}/url", headers=auth(manager_token)).json()
    assert "sig=" in signed["url"] and manager_token not in signed["url"]
    full = db_client.get(signed["url"])
    assert full.status_code == 200 and full.headers["content-type"] == "video/mp4"
    assert len(full.content) == video["size_bytes"]
    part = db_client.get(signed["url"], headers={"Range": "bytes=0-1023"})
    assert part.status_code == 206 and len(part.content) == 1024
    assert db_client.get(f"{API}/media/{video['id']}?sig=0.palsu-tanda-tangan").status_code == 403
    thumb = next(a for a in item["assets"] if a["kind"] == "thumbnail")
    other = db_client.get(f"{API}/content/assets/{thumb['id']}/url", headers=auth(manager_token)).json()
    swapped = other["url"].replace(thumb["id"], video["id"])
    assert db_client.get(swapped).status_code == 403  # tanda tangan tidak bisa dipakai untuk file lain
    dl = db_client.get(
        f"{API}/content/assets/{video['id']}/url?download=true", headers=auth(manager_token)
    ).json()
    assert "attachment" in db_client.get(dl["url"]).headers["content-disposition"]


@needs_ffmpeg
def test_unsourced_important_fact_hard_fails_qc_and_never_reaches_review(
    db_client: TestClient,
    manager_token: str,
    queue: list[uuid.UUID],
    fast_render: None,
    monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    monkeypatch.setenv("TTS_PROVIDER", "mock")
    get_settings.cache_clear()
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    facts = [
        *FACTS[:2],
        {"claim": "Candi ini dibangun dalam satu malam.", "source_url": "", "important": True},
    ]
    created = create(db_client, manager_token, mission["id"], facts=facts).json()
    drain(queue)
    item = detail(db_client, manager_token, created["id"])
    assert item["status"] == "qc_failed" and not item["version"]["qc_passed"]
    assert item["voice_mock"] and "MOCK" in (item["voice_label"] or "")
    assert any("tidak terverifikasi" in h for h in item["quality"]["hard_fails"])
    stages = {s["stage"]: s for s in item["stages"]}
    assert stages["qc"]["task_status"] == "done" and stages["metadata"]["task_status"] == "cancelled"
    assert item["platform_metadata"] == {}  # tidak ada metadata/antrean review

    # Manager memperbaiki brief lewat produksi ulang → versi baru, versi lama tetap tersimpan
    again = db_client.post(
        f"{API}/content/{created['id']}/reproduce", headers=auth(manager_token), json={"note": "Hapus mitos"}
    )
    assert again.status_code == 200, again.text
    body = again.json()
    assert body["current_version"] == 2 and body["status"] == "producing"
    assert [v["version"] for v in body["versions"]] == [1, 2] and body["versions"][0]["status"] == "qc_failed"
    blocked = db_client.post(f"{API}/content/{created['id']}/reproduce", headers=auth(manager_token), json={})
    assert blocked.status_code == 409  # v2 masih diproduksi


def test_production_rules_and_permissions(
    db_client: TestClient,
    manager_token: str,
    viewer_token: str,
    queue: list[uuid.UUID],  # noqa: F811
) -> None:
    blank = running_mission(db_client, manager_token, template_key="blank")
    response = create(db_client, manager_token, blank["id"])
    assert response.status_code == 422 and "Content Factory" in response.json()["detail"]
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    assert create(db_client, viewer_token, mission["id"]).status_code == 403
    bad = create(db_client, manager_token, mission["id"], facts=[{"claim": "x", "source_url": "ftp://a"}])
    assert bad.status_code == 422
    secret = create(db_client, manager_token, mission["id"], angle="kunci sk-ant-api03-" + "a" * 40)
    assert secret.status_code == 422
    assert create(db_client, manager_token, mission["id"], platforms=["myspace"]).status_code == 422
    tools = db_client.get(f"{API}/content/tools", headers=auth(viewer_token)).json()
    assert tools["script_writer"]["mock"] and tools["ffmpeg"]["available"] == HAS_FFMPEG
    assert tools["tts"]["provider"] in ("piper", "espeak", "mock")


@needs_ffmpeg
def test_missing_ffmpeg_fails_permanently_then_retry_resumes(
    db_client: TestClient,
    manager_token: str,
    queue: list[uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    created = create(db_client, manager_token, mission["id"]).json()
    monkeypatch.setenv("FFMPEG_PATH", "/tidak/ada/ffmpeg")
    get_settings.cache_clear()
    results = drain(queue)
    assert results[-1] == "failed" and "queued" not in results  # tidak di-retry: alat tidak terpasang
    item = detail(db_client, manager_token, created["id"])
    assert item["status"] == "failed" and "FFmpeg" in item["version"]["last_error"]
    voice = next(s for s in item["stages"] if s["stage"] == "voice")
    assert voice["run_status"] == "failed" and "FFmpeg" in voice["last_error"]
    monkeypatch.delenv("FFMPEG_PATH")
    get_settings.cache_clear()
    retry = db_client.post(f"{API}/runs/{voice['run_id']}/retry", headers=auth(manager_token))
    assert retry.status_code == 200, retry.text
    assert detail(db_client, manager_token, created["id"])["status"] == "producing"
    with get_session_factory()() as db:
        version = db.scalar(
            select(ArtifactVersion).where(ArtifactVersion.artifact_id == uuid.UUID(created["id"]))
        )
        assert version is not None and version.status == "producing"
        assert db.scalar(select(MediaAsset).where(MediaAsset.kind == "video")) is None


def test_storage_paths_cannot_escape_root(tmp_path: Path) -> None:
    settings = get_settings()
    fake = MediaAsset(path="../../etc/passwd", kind="video", sha256="0" * 64)
    with pytest.raises(content_service.NotFoundError):
        content_service.asset_file(settings, fake)


def test_visual_headline_fits_or_marks_truncation() -> None:
    from PIL import Image, ImageDraw

    from integrations.media.visuals import _fit

    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    full = "Candi Prambanan dibangun pada abad ke-9 Masehi pada masa Kerajaan Mataram Kuno"
    _, _, lines = _fit(draw, full, (80, 72, 64, 56), 900, 5)
    assert " ".join(lines) == full  # muat utuh, tidak ada kata yang hilang diam-diam
    _, _, long = _fit(draw, "kata panjang sekali " * 40, (80, 56), 900, 5)
    assert len(long) == 5 and long[-1].endswith("…")


def test_archiving_mission_closes_unfinished_production(
    db_client: TestClient,
    manager_token: str,
    queue: list[uuid.UUID],
) -> None:
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    created = create(db_client, manager_token, mission["id"]).json()
    assert created["status"] == "producing"
    for action in ("pause", "archive"):
        response = db_client.post(
            f"{API}/missions/{mission['id']}/status", headers=auth(manager_token), json={"action": action}
        )
        assert response.status_code == 200, response.text
    item = detail(db_client, manager_token, created["id"])
    assert item["status"] == "cancelled" and item["version"]["status"] == "cancelled"
    assert "diarsipkan" in item["version"]["last_error"]
    assert {s["task_status"] for s in item["stages"]} == {"cancelled"}
    assert all(s["run_status"] in (None, "cancelled") for s in item["stages"])
    assert set(drain(queue)) <= {"cancelled"}  # antrean lama tidak menjalankan apa pun


def test_espeak_found_in_windows_install_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from integrations.media import tts

    monkeypatch.setattr(tts.shutil, "which", lambda _name: None)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert tts._espeak() is None
    exe = tmp_path / "eSpeak NG" / "espeak-ng.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    assert tts._espeak() == str(exe)
