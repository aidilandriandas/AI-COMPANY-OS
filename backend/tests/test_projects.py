# ruff: noqa: F811 — fixture `queue`/`pub` diimpor
"""Phase 9: Website + Growth & Startup Builder — produksi oleh tim AI, QA, Review Package dengan pratinjau,
approval terikat SHA-256 bundle situs, deploy (MOCK / Netlify API resmi / manual), dan promosi terjadwal."""

from __future__ import annotations

import json
import uuid
import zipfile
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.web import promo
from backend.app.core.config import get_settings
from backend.app.database.session import get_session_factory
from backend.app.models import Approval, ArtifactVersion, HostedSite, PublishJob
from backend.app.services import projects as project_service
from backend.app.services import publishing as svc
from backend.app.services.brain.service import BrainService
from backend.tests.conftest import auth
from backend.tests.test_orchestration import drain, queue, running_mission  # noqa: F401 — fixture
from backend.tests.test_publishing import pub, run_jobs, set_channel  # noqa: F401 — fixture
from integrations.publishing.base import PublishError
from integrations.web import repo
from integrations.web.hosting import DeployRequest
from integrations.web.hosting.netlify import NetlifyAdapter

API = "/api/v1"


def fact(claim: str, url: str = "", title: str = "Sumber", important: bool = True) -> dict[str, Any]:
    return {"claim": claim, "source_url": url, "source_title": title, "important": important}


WEBSITE = {
    "kind": "website",
    "name": "Kebun Kota",
    "tagline": "Panduan berkebun praktis di lahan sempit perkotaan",
    "description": "Panduan berkebun urban untuk pemula di kota besar Indonesia, setiap fakta bersumber.",
    "topic": "berkebun urban",
    "base_url": "https://kebun.example.org",
    "articles": [
        {
            "title": "Menanam cabai di pot",
            "facts": [
                fact(
                    "Cabai membutuhkan sinar matahari langsung minimal enam jam setiap hari.",
                    "https://www.pertanian.go.id/cabai",
                    "Kementan",
                ),
                fact(
                    "Pot berdiameter sekitar tiga puluh sentimeter cukup untuk satu tanaman cabai.",
                    "https://balitsa.litbang.pertanian.go.id/pot",
                    "Balitsa",
                ),
            ],
        },
        {
            "title": "Kompos dari sampah dapur",
            "facts": [
                fact(
                    "Kompos dari sisa sayur umumnya matang dalam empat sampai delapan minggu.",
                    "https://www.menlhk.go.id/kompos",
                    "KLHK",
                )
            ],
        },
    ],
    "platforms": ["website", "x", "linkedin"],
}

STARTUP = {
    "kind": "startup",
    "name": "AntriKu",
    "tagline": "Antrean klinik tanpa menunggu di ruang tunggu",
    "problem": "Pasien klinik kecil menunggu berjam-jam tanpa tahu kapan giliran mereka dipanggil.",
    "solution": "Nomor antrean digital yang bisa dipantau dari ponsel.",
    "audience": "Pasien klinik pratama",
    "differentiation": "Tanpa aplikasi, cukup tautan web.",
    "revenue_model": "Langganan bulanan per klinik.",
    "contact_email": "halo@antriku.example",
    "features": [
        {"title": "Ambil nomor antrean", "description": "Pasien mendapat nomor tanpa datang lebih awal."},
        {"title": "Pantau giliran", "description": "Pasien tahu kapan harus datang."},
    ],
    "facts": [
        fact("Waktu tunggu rata-rata di klinik contoh lebih dari satu jam.", "https://example.org/laporan"),
        fact("Sebagian besar pasien contoh memiliki ponsel pintar.", "https://example.org/statistik"),
    ],
    "platforms": ["website", "linkedin"],
}


def create(client: TestClient, token: str, mission_id: str, body: dict[str, Any]) -> Any:
    return client.post(f"{API}/missions/{mission_id}/projects", headers=auth(token), json=body)


def detail(client: TestClient, token: str, artifact_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/projects/{artifact_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def produce(client: TestClient, token: str, queued: list[uuid.UUID], template: str, body: dict) -> dict:  # type: ignore[type-arg]
    mission = running_mission(client, token, template_key=template)
    response = create(client, token, mission["id"], body)
    assert response.status_code == 201, response.text
    drain(queued, limit=80)
    item = detail(client, token, response.json()["id"])
    item["_mission"] = mission
    return item


def review_of(artifact_id: str) -> Approval:
    with get_session_factory()() as db:
        row = db.scalar(
            select(Approval).where(
                Approval.artifact_id == uuid.UUID(artifact_id), Approval.status == "pending_review"
            )
        )
        assert row is not None
        return row


def approve(client: TestClient, token: str, review_id: str, platforms: list[str]) -> Any:
    return client.post(
        f"{API}/approvals/{review_id}/approve",
        headers=auth(token),
        json={"platforms": platforms, "checklist": svc.WEB_CHECKLIST},
    )


def jobs(review_id: uuid.UUID) -> dict[str, PublishJob]:
    with get_session_factory()() as db:
        rows = db.scalars(select(PublishJob).where(PublishJob.approval_id == review_id))
        return {j.platform: j for j in rows}


# ---------------------------------------------------------------------------- website


def test_website_production_preview_review_and_mock_deploy(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], pub: list[uuid.UUID]
) -> None:
    item = produce(db_client, manager_token, queue, "website-growth", WEBSITE)
    assert item["kind"] == "website"
    assert item["status"] == "ready_for_review", (item["version"], [s for s in item["stages"]])
    assert [s["stage"] for s in item["stages"]] == list(project_service.STAGES["website"])
    assert all(s["task_status"] == "done" for s in item["stages"])
    quality = item["quality"]
    assert quality["passed"] and not quality["hard_fails"] and quality["pass_score"] == 85
    kinds = {a["kind"] for a in item["assets"]}
    assert {"site_bundle", "page", "og_image", "metadata", "document"} <= kinds
    project = item["project"]
    assert "artikel/menanam-cabai-di-pot/index.html" in project["pages"]
    assert all(a["written"] for a in project["articles"])
    entries = item["platform_metadata"]["platforms"]
    assert set(entries) == {"website", "x", "linkedin"} and "{url}" in entries["x"]["caption"]

    settings = get_settings()
    root = settings.storage_root / item["storage_dir"].removeprefix("storage/")
    bundle_asset = next(a for a in item["assets"] if a["kind"] == "site_bundle")
    with zipfile.ZipFile(root / "site.zip") as zf:
        assert "sitemap.xml" in zf.namelist() and "assets/og/home.png" in zf.namelist()
    assert bundle_asset["sha256"] == item["version"]["video_sha256"]

    # Brain: brief + hasil QA
    with get_session_factory()() as db:
        note = BrainService(settings).read_note(
            db, f"01-missions/{item['_mission']['slug']}/websites/{item['slug']}.md"
        )
        assert "QA LULUS" in note.content and item["version"]["video_sha256"] in note.content

    # Pratinjau bertanda tangan: tautan relatif jalan, CSP sandbox, tanda tangan palsu/ditukar ditolak
    signed = db_client.get(f"{API}/projects/{item['id']}/preview-url", headers=auth(manager_token)).json()
    assert manager_token not in signed["url"]
    page = db_client.get(signed["url"])
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "sandbox" in page.headers["content-security-policy"]
    base = signed["url"].rsplit("/", 1)[0]
    assert db_client.get(base + "/artikel/menanam-cabai-di-pot/").status_code == 200
    assert db_client.get(base + "/assets/style.css").headers["content-type"].startswith("text/css")
    assert db_client.get(base + "/../../../etc/passwd").status_code in (403, 404)
    assert db_client.get(base + "/%2e%2e/site.zip").status_code == 404
    fake = base.rsplit("/", 1)[0] + "/9999999999.palsu"
    assert db_client.get(fake + "/index.html").status_code == 403
    version_id = base.split("/")[4]
    swapped = base.replace(version_id, str(uuid.uuid4()))  # tanda tangan tidak berlaku untuk versi lain
    assert db_client.get(swapped + "/index.html").status_code == 403

    # Review Package website: data proyek + checklist web
    review = review_of(item["id"])
    package = db_client.get(f"{API}/approvals/{review.id}", headers=auth(manager_token)).json()
    assert package["review"]["kind"] == "website" and package["project"]["pages"]
    assert package["checklist"] == svc.WEB_CHECKLIST
    assert {p["platform"] for p in package["plan"]} == {"website", "x", "linkedin"}

    # Deploy MOCK (adapter mock, mode API) + posting MOCK: deploy tidak menghasilkan URL → promosi ditahan
    set_channel("website", adapter="mock", mode="api", account_label="MOCK", connected_at=None)
    set_channel("x", adapter="mock", mode="api", account_label="MOCK")
    response = approve(db_client, manager_token, str(review.id), ["website", "x"])
    assert response.status_code == 200, response.text
    # deploy jalan dulu; deploy MOCK tidak menghasilkan URL → posting X ditahan (tidak memposting tautan palsu)
    assert run_jobs(pub) == ["published", "blocked"]
    by = jobs(review.id)
    assert by["website"].is_mock and by["website"].external_url == ""
    assert "URL situs" in by["x"].last_error
    with get_session_factory()() as db:
        sites = list(db.scalars(select(HostedSite).where(HostedSite.provider == "mock")))
        assert sites and sites[0].url == ""
    receipts = settings.storage_root / "published-mock" / "website"
    assert any(json.loads(p.read_text())["note"].startswith("MOCK") for p in receipts.glob("*.json"))


def test_manual_deploy_url_is_used_by_scheduled_promotion(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], pub: list[uuid.UUID]
) -> None:
    body = {**WEBSITE, "name": "Kebun Kota Manual", "platforms": ["website", "x", "linkedin"]}
    item = produce(db_client, manager_token, queue, "website-growth", body)
    assert item["status"] == "ready_for_review"
    set_channel("website", adapter="none", mode="manual")
    set_channel("x", adapter="mock", mode="api", account_label="MOCK")
    set_channel("linkedin", adapter="none", mode="manual")
    review = review_of(item["id"])
    assert approve(db_client, manager_token, str(review.id), ["website", "x", "linkedin"]).status_code == 200
    by = jobs(review.id)
    assert by["website"].status == "manual_ready" and by["linkedin"].status == "manual_ready"

    # paket manual: ZIP situs; posting LinkedIn belum punya URL
    pkg = db_client.get(
        f"{API}/publishing/jobs/{by['linkedin'].id}/package", headers=auth(manager_token)
    ).json()
    assert pkg["kind"] == "social" and pkg["url_missing"]
    site_pkg = db_client.get(
        f"{API}/publishing/jobs/{by['website'].id}/package", headers=auth(manager_token)
    ).json()
    assert site_pkg["kind"] == "deploy" and site_pkg["video_asset_id"] and site_pkg["hash_ok"]

    assert run_jobs(pub) == ["scheduled"]  # x menunggu deploy manual
    no_url = db_client.post(
        f"{API}/publishing/jobs/{by['website'].id}/mark-published",
        headers=auth(manager_token),
        json={"url": ""},
    )
    assert no_url.status_code == 422
    done = db_client.post(
        f"{API}/publishing/jobs/{by['website'].id}/mark-published",
        headers=auth(manager_token),
        json={"url": "https://kebun-kota.netlify.app"},
    )
    assert done.status_code == 200, done.text

    with get_session_factory()() as db:
        row = db.get(PublishJob, by["x"].id)
        assert row is not None
        row.status, row.scheduled_at = "queued", row.scheduled_at.replace(year=2000)
        db.commit()
    assert svc.execute_job(by["x"].id) == "published"
    receipt = next((get_settings().storage_root / "published-mock" / "x").glob("*.json"))
    text = json.loads(receipt.read_text())["text"]
    assert "https://kebun-kota.netlify.app" in text and "{url}" not in text
    pkg = db_client.get(
        f"{API}/publishing/jobs/{by['linkedin'].id}/package", headers=auth(manager_token)
    ).json()
    assert not pkg["url_missing"] and "https://kebun-kota.netlify.app" in pkg["caption"]
    report = db_client.get(f"{API}/projects/{item['id']}/report", headers=auth(manager_token)).json()
    assert report["site_url"] == "https://kebun-kota.netlify.app" and not report["analytics_connected"]
    assert "TIDAK dikarang" in report["note"]


def test_tampered_site_bundle_invalidates_review(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID], pub: list[uuid.UUID]
) -> None:
    item = produce(db_client, manager_token, queue, "website-growth", {**WEBSITE, "name": "Kebun Ubah"})
    review = review_of(item["id"])
    path = get_settings().storage_root / item["storage_dir"].removeprefix("storage/") / "site.zip"
    path.write_bytes(path.read_bytes() + b"x")
    response = approve(db_client, manager_token, str(review.id), ["website"])
    assert response.status_code == 409 and "SHA-256" in response.text
    with get_session_factory()() as db:
        assert db.get(Approval, review.id).status == "invalidated"  # type: ignore[union-attr]


def test_unsourced_important_fact_fails_qa_and_never_reaches_review(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    body = json.loads(json.dumps(WEBSITE))
    body["name"] = "Kebun Mitos"
    body["articles"][1]["facts"].append(fact("Klaim penting tanpa sumber apa pun."))
    item = produce(db_client, manager_token, queue, "website-growth", body)
    assert item["status"] == "qc_failed"
    assert any("Klaim penting" in h for h in item["quality"]["hard_fails"])
    promo_stage = next(s for s in item["stages"] if s["stage"] == "promo")
    assert promo_stage["task_status"] == "cancelled"
    with get_session_factory()() as db:
        assert not list(db.scalars(select(Approval).where(Approval.artifact_id == uuid.UUID(item["id"]))))


def test_project_validation_and_permissions(
    db_client: TestClient, manager_token: str, viewer_token: str, queue: list[uuid.UUID]
) -> None:
    mission = running_mission(db_client, manager_token, template_key="website-growth")
    mid = mission["id"]
    bad = [
        ({**WEBSITE, "base_url": "http://tidak-aman.example"}, "https://"),
        ({**WEBSITE, "articles": []}, "artikel"),
        ({**WEBSITE, "contact_email": "bukan-email"}, "Email"),
        ({**WEBSITE, "tagline": "kunci sk-ant-api03-" + "A" * 60}, "rahasia"),
        ({**WEBSITE, "platforms": ["website", "myspace"]}, "Platform"),
        ({**STARTUP, "features": []}, "fitur"),
    ]
    for body, message in bad:
        response = create(db_client, manager_token, mid, body)
        assert response.status_code == 422, (message, response.text)
        assert message.lower() in response.text.lower()
    assert create(db_client, viewer_token, mid, WEBSITE).status_code == 403
    cf = running_mission(db_client, manager_token, template_key="content-factory")
    wrong = create(db_client, manager_token, cf["id"], WEBSITE)
    assert wrong.status_code == 422 and "Website + Growth" in wrong.text
    listed = db_client.get(f"{API}/content", headers=auth(manager_token)).json()
    assert all(x["kind"] == "video" for x in listed)  # Content Library video tetap terpisah


# ---------------------------------------------------------------------------- startup


def test_startup_builder_docs_mvp_repo_tests_and_landing(
    db_client: TestClient, manager_token: str, queue: list[uuid.UUID]
) -> None:
    item = produce(db_client, manager_token, queue, "startup-builder", STARTUP)
    assert item["kind"] == "startup"
    assert item["status"] == "ready_for_review", item["version"]
    assert [s["stage"] for s in item["stages"]] == list(project_service.STAGES["startup"])
    project = item["project"]
    names = {d["name"] for d in project["documents"]}
    assert names == {"riset-pasar.md", "validasi-ide.md", "business-plan.md", "prd.md", "pitch.md"}
    assert project["validation"]["score"] == 100 and "heuristik" in project["validation"]["method"]
    assert [s["id"] for s in project["prd"]["stories"]] == ["US-1", "US-2"]
    mvp = project["mvp"]
    assert "app/store.js" in mvp["files"] and "tests/store.test.mjs" in mvp["files"]
    if repo.git_path():
        assert len(mvp["commit"]) == 40 and mvp["commits"][0]["commit"] == mvp["commit"]
    tests = mvp["tests"]
    if tests["ran"]:
        assert tests["passed"] and tests["fail"] == 0 and tests["pass"] >= 3
    assert project["pages"] == ["404.html", "index.html"]
    doc = db_client.get(f"{API}/projects/{item['id']}/documents/prd.md", headers=auth(manager_token)).json()
    assert "US-1" in doc["text"] and "MOCK" in doc["text"]
    code = db_client.get(f"{API}/projects/{item['id']}/mvp/app/store.js", headers=auth(manager_token)).json()
    assert "createStore" in code["text"]
    assert (
        db_client.get(f"{API}/projects/{item['id']}/mvp/.git/config", headers=auth(manager_token)).status_code
        == 404
    )
    assert (
        db_client.get(
            f"{API}/projects/{item['id']}/documents/..%2F..%2Fsite.zip", headers=auth(manager_token)
        ).status_code
        == 404
    )
    signed = db_client.get(f"{API}/projects/{item['id']}/preview-url", headers=auth(manager_token)).json()
    landing = db_client.get(signed["url"]).text
    assert "Ambil nomor antrean" in landing and "mailto:halo@antriku.example" in landing
    listing = db_client.get(f"{API}/projects?kind=startup", headers=auth(manager_token)).json()
    assert [x["id"] for x in listing] == [item["id"]]

    # Revisi Manager → versi baru diproduksi ulang (repo git yang sama per versi baru)
    review = review_of(item["id"])
    response = db_client.post(
        f"{API}/approvals/{review.id}/revision",
        headers=auth(manager_token),
        json={"note": "Tambahkan fitur notifikasi.", "marks": []},
    )
    assert response.status_code == 200, response.text
    again = detail(db_client, manager_token, item["id"])
    assert again["current_version"] == 2 and again["status"] == "producing"


# ---------------------------------------------------------------------------- Netlify


def _netlify(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_netlify_adapter_protocol(tmp_path: Any) -> None:
    data = b"PK-site"
    path = tmp_path / "site.zip"
    path.write_bytes(data)
    import hashlib

    sha = hashlib.sha256(data).hexdigest()
    calls: list[tuple[str, str]] = []
    state = {"polls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert request.headers["authorization"] == "Bearer tok-123456"
        if request.method == "GET" and request.url.path == "/api/v1/sites/old-site":
            return httpx.Response(404, json={"message": "Not Found"})
        if request.method == "POST" and request.url.path == "/api/v1/sites":
            name = json.loads(request.content)["name"]
            if name == "kebun-abc123":
                return httpx.Response(422, json={"message": "name already taken"})
            return httpx.Response(201, json={"id": "site-1", "name": name})
        if request.method == "POST" and request.url.path == "/api/v1/sites/site-1/deploys":
            assert request.headers["content-type"] == "application/zip" and request.content == data
            return httpx.Response(200, json={"id": "dep-1", "state": "uploaded"})
        if request.url.path == "/api/v1/deploys/dep-1":
            state["polls"] += 1
            ready = state["polls"] >= 2
            return httpx.Response(
                200,
                json={
                    "id": "dep-1",
                    "state": "ready" if ready else "processing",
                    "ssl_url": "https://kebun-abc123-1a2b.netlify.app",
                    "name": "kebun-abc123-1a2b",
                },
            )
        return httpx.Response(500)

    adapter = NetlifyAdapter("tok-123456", http=_netlify(handler), sleep=lambda s: None)
    result = adapter.deploy(DeployRequest(path, sha, "kebun-abc123", "old-site", "key"))
    assert result.url == "https://kebun-abc123-1a2b.netlify.app" and not result.mock
    assert result.detail["site_id"] == "site-1" and result.external_id == "dep-1"
    assert ("GET", "/api/v1/sites/old-site") in calls and calls.count(("POST", "/api/v1/sites")) == 2

    with pytest.raises(PublishError) as bad_hash:
        adapter.deploy(DeployRequest(path, "0" * 64, "x", "", "k"))
    assert bad_hash.value.permanent

    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Access Denied"})

    with pytest.raises(PublishError) as denied:
        NetlifyAdapter("tok-123456", http=_netlify(unauthorized)).deploy(
            DeployRequest(path, sha, "x", "", "k")
        )
    assert denied.value.permanent and "Token Netlify" in str(denied.value)

    def broken(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/deploys"):
            return httpx.Response(200, json={"id": "d", "state": "error", "error_message": "bad zip"})
        return httpx.Response(201, json={"id": "s"})

    with pytest.raises(PublishError) as failed:
        NetlifyAdapter("tok-123456", http=_netlify(broken)).deploy(DeployRequest(path, sha, "x", "", "k"))
    assert "bad zip" in str(failed.value)
    with pytest.raises(PublishError):
        NetlifyAdapter("")


def test_netlify_deploy_through_approval_reuses_site(
    db_client: TestClient,
    manager_token: str,
    queue: list[uuid.UUID],
    pub: list[uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sites: list[str] = []
    uploads: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/user":
            return httpx.Response(200, json={"id": "u1", "full_name": "Tim Kebun"})
        if request.method == "POST" and path == "/api/v1/sites":
            sites.append(json.loads(request.content)["name"])
            return httpx.Response(201, json={"id": "site-9", "name": sites[-1]})
        if request.method == "GET" and path == "/api/v1/sites/site-9":
            return httpx.Response(200, json={"id": "site-9"})
        if path == "/api/v1/sites/site-9/deploys":
            uploads.append(request.content)
            return httpx.Response(
                200,
                json={"id": f"dep-{len(uploads)}", "state": "ready", "ssl_url": "https://kebun.netlify.app"},
            )
        return httpx.Response(500)

    monkeypatch.setattr(svc, "HTTP_OVERRIDE", _netlify(handler))
    item = produce(db_client, manager_token, queue, "website-growth", {**WEBSITE, "name": "Kebun Netlify"})
    review = review_of(item["id"])
    # tanpa token → tidak bisa dihubungkan
    no_token = db_client.post(
        f"{API}/publishing/channels/website/connect", headers=auth(manager_token), json={"adapter": "netlify"}
    )
    assert no_token.status_code == 409 and "NETLIFY_AUTH_TOKEN" in no_token.text
    monkeypatch.setenv("NETLIFY_AUTH_TOKEN", "nfp_test_token_123456")
    get_settings.cache_clear()
    connected = db_client.post(
        f"{API}/publishing/channels/website/connect", headers=auth(manager_token), json={"adapter": "netlify"}
    )
    assert connected.status_code == 200, connected.text
    channel = connected.json()["channel"]
    assert (
        channel["adapter"] == "netlify" and channel["account_label"] == "Tim Kebun" and channel["connected"]
    )
    assert "nfp_test_token" not in connected.text
    with get_session_factory()() as db:
        row = svc.channel(db, "website")
        assert row.credentials_encrypted == ""  # token tetap hanya di .env backend
    set_channel("website", mode="api")
    assert approve(db_client, manager_token, str(review.id), ["website"]).status_code == 200
    assert run_jobs(pub) == ["published"]
    by = jobs(review.id)
    assert by["website"].external_url == "https://kebun.netlify.app" and not by["website"].is_mock
    with get_session_factory()() as db:
        bundle_sha = db.get(ArtifactVersion, review.version_id).video_sha256  # type: ignore[union-attr]
    import hashlib

    assert hashlib.sha256(uploads[0]).hexdigest() == bundle_sha  # yang di-deploy = yang di-approve
    detail_after = detail(db_client, manager_token, item["id"])
    assert detail_after["site_url"] == "https://kebun.netlify.app"
    assert detail_after["status"] == "published"
    assert len(sites) == 1

    # Versi berikutnya memakai situs Netlify yang sama (tanpa membuat situs baru)
    response = db_client.post(
        f"{API}/projects/{item['id']}/reproduce", headers=auth(manager_token), json={"note": "Perbarui."}
    )
    assert response.status_code == 200, response.text
    drain(queue, limit=80)
    review2 = review_of(item["id"])
    assert approve(db_client, manager_token, str(review2.id), ["website"]).status_code == 200
    assert run_jobs(pub) == ["published"]
    assert len(sites) == 1 and len(uploads) == 2


def test_web_platforms_and_checklist_are_separate_from_video(
    db_client: TestClient, manager_token: str
) -> None:
    status = db_client.get(f"{API}/publishing/status", headers=auth(manager_token)).json()
    channels = {c["platform"]: c for c in status["channels"]}
    assert {"website", "x", "linkedin", "facebook_page", "instagram_post"} <= set(channels)
    assert channels["website"]["kind"] == "deploy" and "netlify" in channels["website"]["api_adapters"]
    assert channels["x"]["kind"] == "social" and channels["x"]["api_adapters"] == ["mock"]
    assert channels["youtube_shorts"]["kind"] == "video"
    assert "netlify" not in channels["x"]["api_adapters"]
    bad = db_client.post(
        f"{API}/publishing/channels/x/connect", headers=auth(manager_token), json={"adapter": "netlify"}
    )
    assert bad.status_code == 422
    assert promo.PLATFORMS["x"]["text_max"] == 280
