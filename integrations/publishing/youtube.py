"""YouTube Shorts lewat API resmi (YouTube Data API v3) + OAuth 2.0 (authorization code + PKCE).

* Tidak ada browser automation. Scope minimum: `youtube.upload` (+ `youtube.readonly` untuk nama channel).
* Video vertikal ≤ 60 detik otomatis menjadi Shorts.
* Catatan kebijakan Google: project API yang belum lolos audit hanya boleh mengunggah video **private**.
  Status tayang dari respons YouTube ditampilkan apa adanya.
* `http` dapat diganti (httpx.MockTransport) sehingga protokol bisa diuji tanpa jaringan.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from integrations.publishing.base import PublishError, PublishRequest, PublishResult

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
)
CATEGORY_EDUCATION = "27"
TIMEOUT = httpx.Timeout(30.0, read=300.0, write=300.0)


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str
    redirect_uri: str


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorization_url(client: OAuthClient, state: str, code_challenge: str) -> str:
    params = {
        "client_id": client.client_id,
        "redirect_uri": client.redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _client(http: httpx.Client | None) -> httpx.Client:
    return http or httpx.Client(timeout=TIMEOUT)


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    err = body.get("error")
    if isinstance(err, dict):
        reasons = ", ".join(e.get("reason", "") for e in err.get("errors", []) if e.get("reason"))
        return f"HTTP {response.status_code}: {err.get('message', '')}" + (f" ({reasons})" if reasons else "")
    desc = body.get("error_description") or err or ""
    return f"HTTP {response.status_code}: {desc}".strip()


def exchange_code(
    client: OAuthClient, code: str, verifier: str, *, http: httpx.Client | None = None
) -> dict[str, Any]:
    response = _client(http).post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": client.redirect_uri,
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "code_verifier": verifier,
        },
    )
    if response.status_code != 200:
        raise PublishError("Penukaran kode OAuth gagal: " + _error_text(response), permanent=True)
    return _token_record(response.json(), previous_refresh="")


def _token_record(body: dict[str, Any], *, previous_refresh: str) -> dict[str, Any]:
    if not body.get("access_token"):
        raise PublishError("Respons token Google tidak berisi access_token.", permanent=True)
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or previous_refresh,
        "expires_at": int(time.time()) + int(body.get("expires_in", 3600)) - 60,
        "scope": body.get("scope", ""),
    }


def refresh(
    client: OAuthClient, credentials: dict[str, Any], *, http: httpx.Client | None = None
) -> dict[str, Any]:
    token = credentials.get("refresh_token", "")
    if not token:
        raise PublishError("Tidak ada refresh token — hubungkan ulang akun YouTube.", permanent=True)
    response = _client(http).post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": token,
            "client_id": client.client_id,
            "client_secret": client.client_secret,
        },
    )
    if response.status_code == 400 or response.status_code == 401:
        raise PublishError(
            "Akses YouTube dicabut/kedaluwarsa (" + _error_text(response) + "). Hubungkan ulang akun.",
            permanent=True,
        )
    if response.status_code != 200:
        raise PublishError("Refresh token gagal: " + _error_text(response))
    return _token_record(response.json(), previous_refresh=token)


def revoke(credentials: dict[str, Any], *, http: httpx.Client | None = None) -> bool:
    token = credentials.get("refresh_token") or credentials.get("access_token")
    if not token:
        return False
    try:
        return _client(http).post(REVOKE_URL, data={"token": token}).status_code == 200
    except httpx.HTTPError:
        return False


def channel_info(access_token: str, *, http: httpx.Client | None = None) -> dict[str, str]:
    response = _client(http).get(
        CHANNELS_URL,
        params={"part": "snippet", "mine": "true"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.status_code != 200:
        raise PublishError("Gagal membaca channel YouTube: " + _error_text(response), permanent=True)
    items = response.json().get("items") or []
    if not items:
        raise PublishError("Akun Google ini belum memiliki channel YouTube.", permanent=True)
    return {"id": items[0]["id"], "title": items[0].get("snippet", {}).get("title", "")}


def video_body(metadata: dict[str, Any], visibility: str) -> dict[str, Any]:
    tags: list[str] = []
    total = 0
    for tag in metadata.get("hashtags", []):
        clean = tag.lstrip("#").strip()
        if clean and total + len(clean) + 1 <= 450:
            tags.append(clean)
            total += len(clean) + 1
    return {
        "snippet": {
            "title": (metadata.get("title") or "Video")[:100],
            "description": metadata.get("caption", "")[:5000],
            "tags": tags,
            "categoryId": CATEGORY_EDUCATION,
        },
        "status": {
            "privacyStatus": visibility if visibility in ("public", "unlisted", "private") else "private",
            "selfDeclaredMadeForKids": False,
        },
    }


def _chunks(path: Any, size: int = 1024 * 1024) -> Iterator[bytes]:
    with open(path, "rb") as handle:
        while chunk := handle.read(size):
            yield chunk


class YouTubeAdapter:
    name = "youtube"
    mock = False

    def __init__(
        self,
        client: OAuthClient,
        credentials: dict[str, Any],
        *,
        on_credentials: Callable[[dict[str, Any]], None] | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self.client = client
        self.credentials = dict(credentials)
        self.on_credentials = on_credentials
        self.http = _client(http)

    def _token(self, *, force: bool = False) -> str:
        if force or int(self.credentials.get("expires_at", 0)) <= int(time.time()):
            self.credentials = refresh(self.client, self.credentials, http=self.http)
            if self.on_credentials:
                self.on_credentials(self.credentials)
        return str(self.credentials["access_token"])

    def _start_session(self, request: PublishRequest, size: int, token: str) -> httpx.Response:
        return self.http.post(
            UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(size),
            },
            json=video_body(request.metadata, request.visibility),
        )

    def publish(self, request: PublishRequest) -> PublishResult:
        if not request.video_path.is_file():
            raise PublishError("File video tidak ditemukan.", permanent=True)
        size = request.video_path.stat().st_size
        try:
            token = self._token()
            session = self._start_session(request, size, token)
            if session.status_code == 401:
                token = self._token(force=True)
                session = self._start_session(request, size, token)
            _raise_for(session, "Memulai upload")
            location = session.headers.get("location")
            if not location:
                raise PublishError("YouTube tidak mengembalikan URL sesi upload.")
            uploaded = self.http.put(
                location,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                },
                content=_chunks(request.video_path),
            )
            _raise_for(uploaded, "Mengunggah video")
            video = uploaded.json()
        except httpx.HTTPError as exc:
            raise PublishError(f"Jaringan ke YouTube gagal: {type(exc).__name__}") from exc
        video_id = str(video.get("id", ""))
        if not video_id:
            raise PublishError("Respons YouTube tidak berisi ID video.")
        detail: dict[str, Any] = {
            "privacy_status": video.get("status", {}).get("privacyStatus", ""),
            "upload_status": video.get("status", {}).get("uploadStatus", ""),
        }
        if request.thumbnail_path and request.thumbnail_path.is_file():
            detail["thumbnail"] = self._thumbnail(video_id, request.thumbnail_path, token)
        return PublishResult(video_id, f"https://youtube.com/shorts/{video_id}", False, detail)

    def _thumbnail(self, video_id: str, path: Any, token: str) -> str:
        """Thumbnail kustom butuh channel terverifikasi; kegagalan tidak membatalkan upload."""
        try:
            response = self.http.post(
                THUMBNAIL_URL,
                params={"videoId": video_id},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "image/png"},
                content=path.read_bytes(),
            )
        except httpx.HTTPError as exc:
            return f"gagal ({type(exc).__name__})"
        return "terpasang" if response.status_code == 200 else "gagal: " + _error_text(response)


def _raise_for(response: httpx.Response, step: str) -> None:
    if response.status_code in (200, 201):
        return
    message = f"{step} ditolak YouTube: {_error_text(response)}"
    # 5xx & kuota harian habis = sementara (dicoba lagi); 4xx lain = permanen (data/izin salah).
    transient = response.status_code >= 500 or response.status_code == 429 or "quotaExceeded" in message
    raise PublishError(message, permanent=not transient)
