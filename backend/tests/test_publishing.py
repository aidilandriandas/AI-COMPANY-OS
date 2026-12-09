# ruff: noqa: F811 — fixture `queue` diimpor dari test_orchestration
"""Phase 8: Approval Center (Review Package, checklist, hash, masa berlaku, revisi, tolak, edit metadata)
dan Publishing (validasi ulang sebelum upload, adapter MOCK/YouTube, Manual Publishing Mode, jadwal & batas
harian, idempotensi, retry, OAuth terenkripsi, notifikasi)."""

from __future__ import annotations

import copy
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.content import metadata as md
from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import (
    Approval,
    Artifact,
    ArtifactVersion,
    MediaAsset,
    MemoryNote,
    Notification,
    PublishingChannel,
    PublishJob,
)
from backend.app.security import crypto
from backend.app.services import publishing as svc
from backend.app.services import run_queue
from backend.app.services.brain.service import BrainService
from backend.app.services.errors import ForbiddenError
from backend.app.services.policy import PolicyActor
from backend.tests.conftest import auth
from backend.tests.test_orchestration import drain, queue, running_mission  # noqa: F401 — fixture
from integrations.media import ffmpeg, pipeline
from integrations.publishing import youtube
from integrations.publishing.base import PublishError, PublishRequest
from integrations.publishing.mock import MockAdapter

API = "/api/v1"
HAS_FFMPEG = ffmpeg.find_tools() is not None
SCRIPT = {
    "title": "Rahasia Candi Prambanan",
    "topic": "Candi Prambanan",
    "hook": "Tahukah kamu 2 fakta tentang Candi Prambanan?",
    "scenes": [
        {"index": 1, "kind": "hook", "narration": "Tahukah kamu 2 fakta tentang Candi Prambanan?"},
        {"index": 2, "kind": "fact", "narration": "Pertama, Prambanan dibangun abad ke-9."},
        {"index": 3, "kind": "cta", "narration": "Ikuti untuk cerita berikutnya."},
    ],
}
SOURCES = [{"key": "s1", "title": "UNESCO", "url": "https://whc.unesco.org/en/list/642/"}]


# ---------------------------------------------------------------------------- fixtures & helpers


@pytest.fixture()
def pub(queue: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Publishing aktif + kunci enkripsi; job upload dicatat (tidak dijalankan otomatis)."""
    monkeypatch.setenv("PUBLISHING_ENABLED", "true")
    monkeypatch.setenv("ENCRYPTION_KEY", "test-encryption-key-" + "y" * 40)
    monkeypatch.setenv("PUBLISH_RETRY_BACKOFF_SECONDS", "0")
    get_settings.cache_clear()
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(run_queue, "enqueue_publish", lambda job_id: jobs.append(job_id) or True)
    return jobs


def run_jobs(jobs: list[uuid.UUID]) -> list[str]:
    results = []
    while jobs:
        results.append(svc.execute_job(jobs.pop(0)))
    return results


def manager() -> PolicyActor:
    return PolicyActor(
        kind="human",
        label="manager",
        user_id=uuid.uuid4(),
        permissions=frozenset({"approval:decide", "publishing:manage", "settings:manage", "missions:manage"}),
    )


def ready_content(
    mission_id: str, *, title: str = "Rahasia Candi Prambanan", platforms: list[str] | None = None
) -> dict[str, str]:
    """Versi konten lulus QC (file video nyata di storage) + Review Package — tanpa render (cepat)."""
    settings = get_settings()
    platforms = platforms or list(md.PLATFORMS)
    slug = f"{title.lower().replace(' ', '-')}-{uuid.uuid4().hex[:6]}"
    with get_session_factory()() as db:
        artifact = Artifact(
            mission_id=uuid.UUID(mission_id),
            kind="video",
            title=title,
            slug=slug,
            topic=title,
            brief={},
            platforms=platforms,
            status="ready_for_review",
            current_version=1,
            brain_path=f"01-missions/x/content/{slug}.md",
            created_by_label="manager",
        )
        db.add(artifact)
        db.flush()
        meta = md.build_metadata(SCRIPT, SOURCES, platforms=platforms)
        version = ArtifactVersion(
            artifact_id=artifact.id,
            version=1,
            status="ready_for_review",
            stage="metadata",
            storage_dir=f"videos/test/{slug}/v1",
            script=SCRIPT,
            voice={"label": "eSpeak"},
            platform_metadata=meta,
            metadata_hash=meta["hash"],
            qc_score=92.0,
            qc_passed=True,
            duration_seconds=35.0,
        )
        db.add(version)
        db.flush()
        folder = settings.storage_root / version.storage_dir
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / "video.mp4"
        video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + uuid.uuid4().bytes * 64)
        version.video_sha256 = pipeline.sha256_file(video)
        db.add(
            MediaAsset(
                artifact_id=artifact.id,
                version_id=version.id,
                kind="video",
                path=f"{version.storage_dir}/video.mp4",
                sha256=version.video_sha256,
                size_bytes=video.stat().st_size,
                mime="video/mp4",
                origin="generated",
                license="owned-generated",
                provider="ffmpeg",
                is_mock=False,
            )
        )
        review = svc.open_review(db, version, artifact, actor_label="Fajar (seo)")
        db.commit()
        return {
            "artifact": str(artifact.id),
            "version": str(version.id),
            "review": str(review.id),
            "video": str(video),
        }


def set_channel(platform: str, **values: Any) -> None:
    with get_session_factory()() as db:
        svc.ensure_channels(db)
        row = db.get(PublishingChannel, platform)
        assert row is not None
        values.setdefault("window_start", "00:00")
        values.setdefault("window_end", "23:59")
        values.setdefault("default_time", "12:00")
        for key, value in values.items():
            setattr(row, key, value)
        db.commit()


def connect_mock_api(platform: str = "youtube_shorts", **values: Any) -> None:
    set_channel(platform, adapter="mock", mode="api", account_label="Akun MOCK", **values)


def package(client: TestClient, token: str, review_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/approvals/{review_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def approve(client: TestClient, token: str, review_id: str, **overrides: Any) -> Any:
    checklist = client.get(f"{API}/approvals/checklist", headers=auth(token)).json()
    body: dict[str, Any] = {"platforms": ["youtube_shorts"], "checklist": checklist}
    body.update(overrides)
    return client.post(f"{API}/approvals/{review_id}/approve", headers=auth(token), json=body)


def jobs_of(review_id: str) -> list[PublishJob]:
    with get_session_factory()() as db:
        return list(db.scalars(select(PublishJob).where(PublishJob.approval_id == uuid.UUID(review_id))))


def review_row(review_id: str) -> Approval:
    with get_session_factory()() as db:
        row = db.get(Approval, uuid.UUID(review_id))
        assert row is not None
        return row


def pending_for(version_id: str) -> list[Approval]:
    with get_session_factory()() as db:
        return list(
            db.scalars(
                select(Approval).where(
                    Approval.version_id == uuid.UUID(version_id), Approval.status == "pending_review"
                )
            )
        )


# ---------------------------------------------------------------------------- unit


def test_crypto_roundtrip_and_key_required(monkeypatch: pytest.MonkeyPatch, tmp_settings: Any) -> None:
    monkeypatch.setenv("ENCRYPTION_KEY", "kunci-rahasia-panjang-" + "z" * 30)
    get_settings.cache_clear()
    settings = get_settings()
    token = crypto.encrypt_json(settings, {"access_token": "ya29.rahasia", "refresh_token": "1//r"})
    assert "ya29" not in token and crypto.decrypt_json(settings, token)["refresh_token"] == "1//r"
    monkeypatch.setenv("ENCRYPTION_KEY", "kunci-lain-yang-berbeda-" + "q" * 30)
    get_settings.cache_clear()
    with pytest.raises(crypto.CredentialError):
        crypto.decrypt_json(get_settings(), token)
    monkeypatch.setenv("ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(crypto.CredentialError):
        crypto.encrypt_json(get_settings(), {"a": 1})


def test_mock_adapter_is_idempotent_and_labelled(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    adapter = MockAdapter(tmp_path / "receipts")
    req = PublishRequest("tiktok", video, None, {"caption": "hai"}, "key-123")
    first, second = adapter.publish(req), adapter.publish(req)
    assert first.mock and first.external_id == second.external_id and second.detail.get("replayed")
    assert len(list((tmp_path / "receipts" / "tiktok").glob("*.json"))) == 1
    with pytest.raises(PublishError) as exc:
        adapter.publish(PublishRequest("tiktok", tmp_path / "tidak-ada.mp4", None, {}, "k2"))
    assert exc.value.permanent


def _google(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_youtube_adapter_protocol(tmp_path: Path) -> None:
    client = youtube.OAuthClient("cid", "csecret", "http://127.0.0.1:8000/cb")
    verifier, challenge = youtube.pkce_pair()
    url = urlparse(youtube.authorization_url(client, "st4te", challenge))
    query = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and query["code_challenge_method"] == ["S256"]
    assert query["access_type"] == ["offline"] and "youtube.upload" in query["scope"][0]
    assert 43 <= len(verifier) <= 128

    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 3000)
    thumb = tmp_path / "t.png"
    thumb.write_bytes(b"png")
    seen: list[str] = []
    state = {"expired_once": True}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.path == "/token":
            form = parse_qs(request.content.decode())
            assert form["grant_type"] == ["refresh_token"] and form["client_secret"] == ["csecret"]
            return httpx.Response(200, json={"access_token": "baru", "expires_in": 3600})
        if request.url.path == "/upload/youtube/v3/videos" and request.method == "POST":
            if state["expired_once"]:
                state["expired_once"] = False
                return httpx.Response(401, json={"error": {"message": "expired"}})
            body = json.loads(request.content)
            assert body["snippet"]["title"] == "Judul" and body["snippet"]["tags"] == ["Shorts", "Candi"]
            assert (
                body["status"]["privacyStatus"] == "public"
                and request.headers["authorization"] == "Bearer baru"
            )
            assert request.headers["x-upload-content-length"] == "3000"
            return httpx.Response(200, headers={"location": "https://www.googleapis.com/upload/session/1"})
        if request.url.path == "/upload/session/1":
            assert request.read() == b"x" * 3000
            return httpx.Response(
                200, json={"id": "vid123", "status": {"privacyStatus": "private", "uploadStatus": "uploaded"}}
            )
        if request.url.path == "/upload/youtube/v3/thumbnails/set":
            return httpx.Response(403, json={"error": {"message": "akun belum terverifikasi"}})
        return httpx.Response(404)

    saved: list[dict[str, Any]] = []
    adapter = youtube.YouTubeAdapter(
        client,
        {"access_token": "lama", "refresh_token": "r1", "expires_at": 9_999_999_999},
        on_credentials=saved.append,
        http=_google(handler),
    )
    result = adapter.publish(
        PublishRequest(
            "youtube_shorts",
            video,
            thumb,
            {"title": "Judul", "caption": "c", "hashtags": ["#Shorts", "#Candi"]},
            "k",
            "public",
        )
    )
    assert result.external_id == "vid123" and result.url.endswith("/shorts/vid123") and not result.mock
    assert result.detail["privacy_status"] == "private" and result.detail["thumbnail"].startswith("gagal")
    assert saved and saved[0]["refresh_token"] == "r1"  # token baru disimpan, refresh token dipertahankan

    def quota(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "q", "errors": [{"reason": "quotaExceeded"}]}})

    def bad(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "invalid title"}})

    creds = {"access_token": "a", "refresh_token": "r", "expires_at": 9_999_999_999}
    with pytest.raises(PublishError) as exc:
        youtube.YouTubeAdapter(client, creds, http=_google(quota)).publish(
            PublishRequest("youtube_shorts", video, None, {"title": "x"}, "k")
        )
    assert not exc.value.permanent  # kuota habis: dicoba lagi nanti
    with pytest.raises(PublishError) as exc:
        youtube.YouTubeAdapter(client, creds, http=_google(bad)).publish(
            PublishRequest("youtube_shorts", video, None, {"title": "x"}, "k")
        )
    assert exc.value.permanent

    def revoked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(PublishError) as exc:
        youtube.refresh(client, creds, http=_google(revoked))
    assert exc.value.permanent and "Hubungkan ulang" in str(exc.value)


def test_next_slot_respects_window_and_daily_limit(db_client: TestClient, manager_token: str) -> None:
    settings = get_settings()
    with get_session_factory()() as db:
        row = svc.channel(db, "tiktok")
        row.window_start, row.window_end, row.daily_limit = "08:00", "21:00", 2
        db.commit()
        tz = svc._tz(settings)
        early = datetime(2027, 1, 5, 6, 0, tzinfo=tz)
        assert svc.next_slot(db, settings, row, early).astimezone(tz) == datetime(2027, 1, 5, 8, 0, tzinfo=tz)
        late = datetime(2027, 1, 5, 22, 0, tzinfo=tz)
        assert svc.next_slot(db, settings, row, late).astimezone(tz) == datetime(2027, 1, 6, 8, 0, tzinfo=tz)
        inside = datetime(2027, 1, 5, 10, 30, tzinfo=tz)
        assert svc.next_slot(db, settings, row, inside) == inside.astimezone(UTC)


# ---------------------------------------------------------------------------- Approval Center


@pytest.mark.skipif(not HAS_FFMPEG, reason="FFmpeg tidak terpasang")
def test_real_production_enters_approval_center_then_auto_uploads(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID], queue: list[uuid.UUID], monkeypatch: Any
) -> None:
    from backend.tests.test_content import FACTS

    monkeypatch.setenv("RENDER_PRESET", "ultrafast")
    get_settings.cache_clear()
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    created = db_client.post(
        f"{API}/missions/{mission['id']}/content",
        headers=auth(manager_token),
        json={"title": "Rahasia Candi Borobudur", "topic": "Candi Borobudur", "facts": FACTS},
    ).json()
    drain(queue)
    reviews = db_client.get(f"{API}/approvals", headers=auth(manager_token)).json()
    assert len(reviews) == 1 and reviews[0]["artifact_id"] == created["id"]
    pkg = package(db_client, manager_token, reviews[0]["id"])
    assert pkg["integrity"]["ok"] and pkg["content"]["video_asset_id"] and pkg["content"]["quality"]["passed"]
    assert pkg["subtitles_srt"].startswith("1\n") and pkg["cost"]["total"] == 0
    assert {p["mode"] for p in pkg["plan"]} == {"manual"} and pkg["checklist"] and pkg["queue_total"] == 1
    assert pkg["review"]["video_sha256"] == pkg["content"]["version"]["video_sha256"]
    notes = db_client.get(f"{API}/notifications", headers=auth(manager_token)).json()
    assert notes["unread"] >= 1 and notes["items"][0]["kind"] == "approval.review_requested"

    connect_mock_api("youtube_shorts")
    response = approve(db_client, manager_token, reviews[0]["id"], platforms=["youtube_shorts", "tiktok"])
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved["review"]["status"] == "approved" and approved["content"]["status"] == "approved"
    by_platform = {j["platform"]: j for j in approved["jobs"]}
    assert (
        by_platform["youtube_shorts"]["mode"] == "api" and by_platform["tiktok"]["status"] == "manual_ready"
    )
    assert run_jobs(pub) == ["published"]
    job = next(j for j in jobs_of(reviews[0]["id"]) if j.platform == "youtube_shorts")
    assert job.is_mock and job.external_id.startswith("mock-")
    receipts = list((get_settings().storage_root / "published-mock" / "youtube_shorts").glob("*.json"))
    assert len(receipts) == 1 and json.loads(receipts[0].read_text())["note"].startswith("MOCK")


def test_decisions_are_manager_only_and_checklist_is_enforced(
    db_client: TestClient, manager_token: str, operator_token: str, viewer_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"])
    review = ids["review"]
    assert package(db_client, operator_token, review)["review"]["status"] == "pending_review"  # boleh melihat
    for token in (operator_token, viewer_token):
        assert approve(db_client, token, review).status_code == 403
        assert (
            db_client.post(
                f"{API}/approvals/{review}/reject", headers=auth(token), json={"reason": "jelek sekali"}
            ).status_code
            == 403
        )
    partial = approve(db_client, manager_token, review, checklist=svc.DEFAULT_CHECKLIST[:2])
    assert partial.status_code == 422 and "Checklist" in partial.json()["detail"]
    assert approve(db_client, manager_token, review, platforms=[]).status_code == 422
    assert approve(db_client, manager_token, review, platforms=["myspace"]).status_code == 422
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (
        approve(db_client, manager_token, review, schedule_mode="schedule", schedule_at=past).status_code
        == 422
    )
    far = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    assert (
        approve(db_client, manager_token, review, schedule_mode="schedule", schedule_at=far).status_code
        == 422
    )
    agent = PolicyActor(
        kind="agent", label="ai-ceo", user_id=None, permissions=frozenset({"approval:decide"})
    )
    with get_session_factory()() as db, pytest.raises(ForbiddenError):
        svc.approve(
            db,
            get_settings(),
            agent,
            uuid.UUID(review),
            svc.ApproveInput(platforms=["youtube_shorts"], checklist=svc.DEFAULT_CHECKLIST),
        )
    assert review_row(review).status == "pending_review"
    ok = approve(db_client, manager_token, review)
    assert ok.status_code == 200 and approve(db_client, manager_token, review).status_code == 409
    # checklist dapat dikonfigurasi (settings:manage), operator tidak
    put = db_client.put(
        f"{API}/approvals/checklist", headers=auth(manager_token), json={"items": ["Sudah ditonton"]}
    )
    assert put.status_code == 200 and put.json() == ["Sudah ditonton"]
    assert (
        db_client.put(
            f"{API}/approvals/checklist", headers=auth(operator_token), json={"items": ["x"]}
        ).status_code
        == 403
    )


def test_approval_is_bound_to_video_and_metadata_hash(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    connect_mock_api("youtube_shorts")
    ids = ready_content(mission["id"])
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    assert (
        approve(
            db_client, manager_token, ids["review"], schedule_mode="schedule", schedule_at=future
        ).status_code
        == 200
    )
    [job] = jobs_of(ids["review"])
    assert job.status == "scheduled" and job.video_sha256 == review_row(ids["review"]).video_sha256
    Path(ids["video"]).write_bytes(b"video diganti agent setelah approval")  # artefak berubah
    with get_session_factory()() as db:
        row = db.get(PublishJob, job.id)
        assert row is not None
        row.scheduled_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
        assert svc.tick(db, get_settings())["dispatched"] == 1
    assert run_jobs(pub) == ["cancelled"]
    assert review_row(ids["review"]).status == "invalidated"
    [fresh] = pending_for(ids["version"])
    assert fresh.video_sha256 == pipeline.sha256_file(Path(ids["video"]))  # review ulang atas file yang BARU
    with get_session_factory()() as db:
        kinds = [n.kind for n in db.scalars(select(Notification))]
        assert "approval.invalidated" in kinds
        version = db.get(ArtifactVersion, uuid.UUID(ids["version"]))
        assert version is not None and version.status == "ready_for_review"

    # metadata diubah agent setelah approval → batal juga
    assert approve(db_client, manager_token, str(fresh.id)).status_code == 200
    with get_session_factory()() as db:
        version = db.get(ArtifactVersion, uuid.UUID(ids["version"]))
        assert version is not None
        meta = copy.deepcopy(version.platform_metadata)
        meta["platforms"]["youtube_shorts"]["title"] = "Judul diubah diam-diam"
        version.platform_metadata = meta
        db.commit()
    with get_session_factory()() as db:
        svc.dispatch_due(db, get_settings())
    assert run_jobs(pub) == ["cancelled"]
    assert review_row(str(fresh.id)).status == "invalidated"
    assert "Metadata" in review_row(str(fresh.id)).invalid_reason


def test_upload_revalidated_against_kill_switch_and_publishing_flag(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID], monkeypatch: Any
) -> None:
    mission = running_mission(db_client, manager_token)
    connect_mock_api("youtube_shorts")
    ids = ready_content(mission["id"])
    monkeypatch.setenv("PUBLISHING_ENABLED", "false")
    get_settings.cache_clear()
    assert approve(db_client, manager_token, ids["review"]).status_code == 200
    assert run_jobs(pub) == ["blocked"]
    [job] = jobs_of(ids["review"])
    assert "PUBLISHING_ENABLED=false" in job.last_error
    status = db_client.get(f"{API}/publishing/status", headers=auth(manager_token)).json()
    assert status["publishing_enabled"] is False and status["require_manager_review_before_upload"] is True

    monkeypatch.setenv("PUBLISHING_ENABLED", "true")
    get_settings.cache_clear()
    ks = db_client.post(
        f"{API}/kill-switch", headers=auth(manager_token), json={"active": True, "reason": "uji"}
    )
    assert ks.status_code == 200, ks.text
    assert (
        db_client.post(f"{API}/publishing/jobs/{job.id}/retry", headers=auth(manager_token)).status_code
        == 200
    )
    assert run_jobs(pub) == ["blocked"] and "Kill Switch" in jobs_of(ids["review"])[0].last_error
    other = ready_content(mission["id"], title="Konten Lain")
    assert (
        approve(db_client, manager_token, other["review"]).status_code == 409
    )  # approve ditolak saat Kill Switch

    db_client.post(
        f"{API}/kill-switch", headers=auth(manager_token), json={"active": False, "reason": "selesai"}
    )
    assert (
        db_client.post(f"{API}/publishing/jobs/{job.id}/retry", headers=auth(manager_token)).status_code
        == 200
    )
    assert run_jobs(pub) == ["published"]
    detail = db_client.get(f"{API}/content/{ids['artifact']}", headers=auth(manager_token)).json()
    assert detail["status"] == "published"


def test_expired_approval_requires_new_review(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"])
    assert approve(db_client, manager_token, ids["review"], platforms=["tiktok"]).status_code == 200
    [job] = jobs_of(ids["review"])
    assert job.status == "manual_ready" and job.mode == "manual"
    with get_session_factory()() as db:
        row = db.get(Approval, uuid.UUID(ids["review"]))
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
        assert svc.tick(db, get_settings())["expired"] == 1
    assert review_row(ids["review"]).status == "expired" and jobs_of(ids["review"])[0].status == "cancelled"
    assert len(pending_for(ids["version"])) == 1


def test_daily_limit_pushes_second_upload_to_next_day(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    connect_mock_api("youtube_shorts", daily_limit=1)
    first, second = ready_content(mission["id"]), ready_content(mission["id"], title="Kedua")
    assert approve(db_client, manager_token, first["review"]).status_code == 200
    assert approve(db_client, manager_token, second["review"]).status_code == 200
    [a], [b] = jobs_of(first["review"]), jobs_of(second["review"])
    tz = svc._tz(get_settings())
    assert b.scheduled_at.astimezone(tz).date() > a.scheduled_at.astimezone(tz).date()
    assert b.scheduled_at.astimezone(tz).strftime("%H:%M") == "00:00"
    assert run_jobs(pub) == ["published"]  # hanya job pertama yang jatuh tempo


def test_revision_request_reproduces_new_version(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID], queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token, template_key="content-factory")
    ids = ready_content(mission["id"])
    empty = db_client.post(f"{API}/approvals/{ids['review']}/revision", headers=auth(manager_token), json={})
    assert empty.status_code == 422
    response = db_client.post(
        f"{API}/approvals/{ids['review']}/revision",
        headers=auth(manager_token),
        json={"note": "Hook kurang kuat", "marks": [{"at": 12.4, "note": "subtitle telat"}]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "revision_requested" and response.json()["marks"][0]["at"] == 12.4
    detail = db_client.get(f"{API}/content/{ids['artifact']}", headers=auth(manager_token)).json()
    assert detail["current_version"] == 2 and detail["status"] == "producing"
    assert (
        "Hook kurang kuat" in detail["version"]["revision_note"]
        and "[0:12] subtitle telat" in detail["version"]["revision_note"]
    )
    assert queue  # tim produksi mulai mengerjakan v2


def test_reject_records_learning_in_brain(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"])
    short = db_client.post(
        f"{API}/approvals/{ids['review']}/reject", headers=auth(manager_token), json={"reason": "no"}
    )
    assert short.status_code == 422
    response = db_client.post(
        f"{API}/approvals/{ids['review']}/reject",
        headers=auth(manager_token),
        json={"reason": "Klaim tahun pembangunan perlu sumber primer."},
    )
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    detail = db_client.get(f"{API}/content/{ids['artifact']}", headers=auth(manager_token)).json()
    assert detail["status"] == "rejected"
    with get_session_factory()() as db:
        paths = list(db.scalars(select(MemoryNote.path).where(MemoryNote.path.like("05-learnings/%"))))
        assert paths, "alasan penolakan wajib tercatat di 05-learnings"
        body = BrainService(get_settings()).read_note(db, paths[0]).content
        assert "sumber primer" in body


def test_manager_metadata_edit_is_new_revision_covered_by_approval(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    connect_mock_api("youtube_shorts")
    ids = ready_content(mission["id"])
    url = f"{API}/approvals/{ids['review']}/metadata"
    too_long = db_client.post(
        url, headers=auth(manager_token), json={"platform": "youtube_shorts", "title": "x" * 150}
    )
    assert too_long.status_code == 422
    assert (
        db_client.post(
            url, headers=auth(manager_token), json={"platform": "tiktok", "title": "x"}
        ).status_code
        == 422
    )
    edited = db_client.post(
        url,
        headers=auth(manager_token),
        json={
            "platform": "youtube_shorts",
            "title": "Prambanan: 2 Fakta Mengejutkan",
            "hashtags": ["Shorts", "#Prambanan"],
        },
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert [r["revision"] for r in body["metadata_revisions"]] == [1, 2] and body["metadata_revisions"][1][
        "by_manager"
    ]
    meta = body["content"]["platform_metadata"]["platforms"]["youtube_shorts"]
    assert meta["title"] == "Prambanan: 2 Fakta Mengejutkan" and meta["hashtags"] == ["#Shorts", "#Prambanan"]
    on_disk = json.loads((Path(ids["video"]).parent / "metadata.json").read_text())
    assert on_disk["hash"] == body["content"]["version"]["metadata_hash"]
    assert approve(db_client, manager_token, ids["review"]).status_code == 200
    assert run_jobs(pub) == ["published"]  # hash hasil edit Manager tercakup approval
    after = db_client.post(
        url, headers=auth(manager_token), json={"platform": "youtube_shorts", "title": "lagi"}
    )
    assert after.status_code == 409


def test_manual_publishing_mode_package_and_mark_published(
    db_client: TestClient, manager_token: str, operator_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"], platforms=["instagram_reels"])
    assert approve(db_client, manager_token, ids["review"], platforms=["instagram_reels"]).status_code == 200
    assert pub == []  # manual: tidak ada upload otomatis
    [job] = jobs_of(ids["review"])
    pkg = db_client.get(f"{API}/publishing/jobs/{job.id}/package", headers=auth(manager_token)).json()
    assert (
        pkg["hash_ok"]
        and pkg["approval_valid"]
        and pkg["video_asset_id"]
        and "#" in " ".join(pkg["hashtags"])
    )
    assert pkg["upload_page"].startswith("https://")
    url = f"{API}/publishing/jobs/{job.id}/mark-published"
    assert db_client.post(url, headers=auth(operator_token), json={"url": "https://x"}).status_code == 403
    assert (
        db_client.post(url, headers=auth(manager_token), json={"url": "javascript:alert(1)"}).status_code
        == 422
    )
    done = db_client.post(
        url, headers=auth(manager_token), json={"url": "https://www.instagram.com/reel/abc/"}
    )
    assert done.status_code == 200 and done.json()["status"] == "published"
    assert (
        db_client.get(f"{API}/content/{ids['artifact']}", headers=auth(manager_token)).json()["status"]
        == "published"
    )


def test_cancel_retry_and_transient_failures(
    db_client: TestClient, manager_token: str, operator_token: str, pub: list[uuid.UUID], monkeypatch: Any
) -> None:
    mission = running_mission(db_client, manager_token)
    connect_mock_api("youtube_shorts")
    ids = ready_content(mission["id"])
    future = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    approve(db_client, manager_token, ids["review"], schedule_mode="schedule", schedule_at=future)
    [job] = jobs_of(ids["review"])
    assert (
        db_client.post(f"{API}/publishing/jobs/{job.id}/cancel", headers=auth(operator_token)).status_code
        == 403
    )
    cancelled = db_client.post(f"{API}/publishing/jobs/{job.id}/cancel", headers=auth(manager_token))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"

    other = ready_content(mission["id"], title="Upload Gagal")
    calls = {"n": 0}

    class Flaky:
        name, mock = "mock", True

        def publish(self, request: PublishRequest) -> Any:
            calls["n"] += 1
            raise PublishError("Server platform sibuk (503)")

    monkeypatch.setattr(svc, "build_adapter", lambda *a, **k: Flaky())
    assert approve(db_client, manager_token, other["review"]).status_code == 200
    results = []
    for _ in range(5):
        results += run_jobs(pub)
        with get_session_factory()() as db:
            svc.dispatch_due(db, get_settings())
        if not pub:
            break
    assert results == ["scheduled", "scheduled", "failed"] and calls["n"] == 3  # 3 percobaan lalu berhenti
    [failed] = jobs_of(other["review"])
    assert failed.status == "failed" and "503" in failed.last_error
    with get_session_factory()() as db:
        assert db.scalar(select(Notification).where(Notification.kind == "publish.failed")) is not None


def test_youtube_oauth_connect_stores_encrypted_tokens(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID], monkeypatch: Any
) -> None:
    start = f"{API}/publishing/channels/youtube_shorts/connect"
    unconfigured = db_client.post(start, headers=auth(manager_token), json={"adapter": "youtube"})
    assert unconfigured.status_code == 409 and "YOUTUBE_CLIENT_ID" in unconfigured.json()["detail"]
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "rahasia-klien-google")
    get_settings.cache_clear()
    response = db_client.post(start, headers=auth(manager_token), json={"adapter": "youtube"})
    assert response.status_code == 200, response.text
    query = parse_qs(urlparse(response.json()["authorization_url"]).query)
    assert query["redirect_uri"] == ["http://127.0.0.1:8000/api/v1/publishing/oauth/youtube_shorts/callback"]
    assert "rahasia-klien-google" not in response.text

    def google(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            form = parse_qs(request.content.decode())
            assert form["code"] == ["kode-otorisasi"] and form["code_verifier"]
            return httpx.Response(
                200, json={"access_token": "ya29.akses", "refresh_token": "1//segar", "expires_in": 3599}
            )
        if request.url.path == "/youtube/v3/channels":
            return httpx.Response(
                200, json={"items": [{"id": "UC123", "snippet": {"title": "Sejarah Kita"}}]}
            )
        return httpx.Response(404)

    monkeypatch.setattr(svc, "HTTP_OVERRIDE", _google(google))
    callback = f"{API}/publishing/oauth/youtube_shorts/callback"
    done = db_client.get(
        callback, params={"state": query["state"][0], "code": "kode-otorisasi"}, follow_redirects=False
    )
    assert done.status_code == 303 and "oauth=connected" in done.headers["location"]
    replay = db_client.get(callback, params={"state": query["state"][0], "code": "x"}, follow_redirects=False)
    assert "oauth=error" in replay.headers["location"]  # state sekali pakai
    with get_session_factory()() as db:
        row = db.get(PublishingChannel, "youtube_shorts")
        assert row is not None and row.adapter == "youtube" and row.account_external_id == "UC123"
        assert "ya29" not in row.credentials_encrypted and "segar" not in row.credentials_encrypted
        assert crypto.decrypt_json(get_settings(), row.credentials_encrypted)["refresh_token"] == "1//segar"
    status = db_client.get(f"{API}/publishing/status", headers=auth(manager_token))
    assert "ya29" not in status.text and "segar" not in status.text
    channel = next(c for c in status.json()["channels"] if c["platform"] == "youtube_shorts")
    assert channel["connected"] and channel["account_label"] == "YouTube: Sejarah Kita"
    gone = db_client.post(f"{API}/publishing/channels/youtube_shorts/disconnect", headers=auth(manager_token))
    assert gone.status_code == 200 and not gone.json()["connected"] and gone.json()["mode"] == "manual"


def test_channel_settings_validation_and_mode_requires_account(
    db_client: TestClient, manager_token: str, operator_token: str
) -> None:
    url = f"{API}/publishing/channels/tiktok"
    assert db_client.put(url, headers=auth(manager_token), json={"mode": "api"}).status_code == 409
    assert (
        db_client.put(
            url, headers=auth(manager_token), json={"window_start": "22:00", "window_end": "08:00"}
        ).status_code
        == 422
    )
    assert db_client.put(url, headers=auth(manager_token), json={"window_start": "25:99"}).status_code == 422
    assert db_client.put(url, headers=auth(operator_token), json={"daily_limit": 3}).status_code == 403
    mock = db_client.post(f"{url}/connect", headers=auth(manager_token), json={"adapter": "mock"})
    assert mock.status_code == 200 and mock.json()["channel"]["mock"]
    ok = db_client.put(
        url, headers=auth(manager_token), json={"mode": "api", "daily_limit": 3, "default_time": "19:00"}
    )
    assert ok.status_code == 200 and ok.json()["mode"] == "api" and ok.json()["daily_limit"] == 3


def test_reproduce_and_mission_archive_cancel_pending_publishing(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"])
    future = (datetime.now(UTC) + timedelta(hours=5)).isoformat()
    connect_mock_api("youtube_shorts")
    assert (
        approve(
            db_client, manager_token, ids["review"], schedule_mode="schedule", schedule_at=future
        ).status_code
        == 200
    )
    for action in ("pause", "archive"):
        assert (
            db_client.post(
                f"{API}/missions/{mission['id']}/status", headers=auth(manager_token), json={"action": action}
            ).status_code
            == 200
        )
    assert review_row(ids["review"]).status == "superseded"
    assert jobs_of(ids["review"])[0].status == "cancelled"


def test_notifications_mark_read(db_client: TestClient, manager_token: str, pub: list[uuid.UUID]) -> None:
    mission = running_mission(db_client, manager_token)
    ready_content(mission["id"])
    ready_content(mission["id"], title="Dua")
    data = db_client.get(f"{API}/notifications", headers=auth(manager_token)).json()
    assert data["unread"] == 2
    first = data["items"][0]["id"]
    db_client.post(f"{API}/notifications/read", headers=auth(manager_token), json={"ids": [first]})
    assert db_client.get(f"{API}/notifications", headers=auth(manager_token)).json()["unread"] == 1
    db_client.post(f"{API}/notifications/read", headers=auth(manager_token), json={})
    assert db_client.get(f"{API}/notifications", headers=auth(manager_token)).json()["unread"] == 0


def test_ready_content_from_before_phase8_is_backfilled_into_approval_center(
    db_client: TestClient, manager_token: str, pub: list[uuid.UUID]
) -> None:
    """Konten yang sudah `ready_for_review` sebelum migrasi 0008 (tanpa Approval) muncul di antrean review."""
    settings = get_settings()
    mission = running_mission(db_client, manager_token)
    ids = ready_content(mission["id"])
    with get_session_factory()() as db:
        # simulasi data lama: versi siap review tanpa catatan approval
        db.delete(db.get(Approval, uuid.UUID(ids["review"])))
        db.commit()
        assert svc.tick(db, settings)["backfilled"] == 1
        assert svc.tick(db, settings)["backfilled"] == 0  # idempoten
        rows = list(db.scalars(select(Approval).where(Approval.artifact_id == uuid.UUID(ids["artifact"]))))
        assert [(r.status, str(r.version_id)) for r in rows] == [("pending_review", ids["version"])]
        # review yang ditutup (mis. misi diarsipkan) tidak dibuka lagi oleh backfill
        rows[0].status = "superseded"
        db.commit()
        assert svc.tick(db, settings)["backfilled"] == 0
