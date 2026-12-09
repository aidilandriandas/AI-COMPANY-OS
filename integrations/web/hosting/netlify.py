"""Deploy situs statis ke Netlify lewat API resmi (https://docs.netlify.com/api/get-started/).

Alur (ZIP deploy):
    1. Situs belum ada → `POST /sites` {"name"} (nama unik `<slug>-<6 hex>`).
    2. `POST /sites/{site_id}/deploys` dengan body ZIP (`Content-Type: application/zip`).
    3. Tunggu `GET /deploys/{deploy_id}` sampai `state == "ready"` (atau `error`).
Token (Personal Access Token) hanya dari `.env` backend. `http` dapat diganti `httpx.MockTransport` sehingga
protokol diuji tanpa jaringan. Situs yang dihapus di Netlify (404) dibuat ulang otomatis.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Any

import httpx

from integrations.publishing.base import PublishError, PublishResult
from integrations.web.hosting import DeployRequest

USER_AGENT = "AI-Company-OS/0.9 (+deploy)"


class NetlifyAdapter:
    name = "netlify"
    mock = False

    def __init__(
        self,
        token: str,
        *,
        api_base: str = "https://api.netlify.com/api/v1",
        timeout_seconds: int = 180,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        poll_seconds: float = 2.0,
    ) -> None:
        if not token:
            raise PublishError("NETLIFY_AUTH_TOKEN belum diisi di .env backend.", permanent=True)
        self._token = token
        self._base = api_base.rstrip("/")
        self._timeout = timeout_seconds
        self._http = http or httpx.Client(timeout=httpx.Timeout(30.0, write=300.0, read=120.0))
        self._sleep = sleep
        self._poll = poll_seconds

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "User-Agent": USER_AGENT, **(extra or {})}

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(
                method, self._base + path, headers=self._headers(kwargs.pop("headers", None)), **kwargs
            )
        except httpx.HTTPError as exc:
            raise PublishError(f"Netlify tidak dapat dihubungi: {type(exc).__name__}") from exc

    @staticmethod
    def _raise(response: httpx.Response, step: str) -> None:
        if response.status_code < 400:
            return
        try:
            message = str(response.json().get("message", ""))[:200]
        except ValueError:
            message = ""
        permanent = response.status_code in (400, 401, 403, 404, 413, 422)
        hint = " Token Netlify tidak sah/kedaluwarsa." if response.status_code in (401, 403) else ""
        raise PublishError(
            f"Netlify {step} gagal (HTTP {response.status_code}){': ' + message if message else ''}.{hint}",
            permanent=permanent,
        )

    def _create_site(self, name: str) -> dict[str, Any]:
        candidate = name
        for attempt in range(3):
            response = self._request("POST", "/sites", json={"name": candidate})
            if response.status_code == 422 and attempt < 2:  # nama sudah dipakai
                candidate = f"{name}-{hashlib.sha256(f'{name}:{attempt}'.encode()).hexdigest()[:4]}"
                continue
            self._raise(response, "membuat situs")
            return response.json()
        raise PublishError("Nama situs Netlify selalu bentrok.", permanent=True)

    def deploy(self, request: DeployRequest) -> PublishResult:
        data = request.bundle_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != request.bundle_sha256:
            raise PublishError("SHA-256 bundle tidak cocok dengan yang di-approve.", permanent=True)
        site_id = request.site_id
        if site_id:
            check = self._request("GET", f"/sites/{site_id}")
            if check.status_code == 404:
                site_id = ""
            else:
                self._raise(check, "membaca situs")
        if not site_id:
            site = self._create_site(request.site_name)
            site_id = str(site["id"])
        response = self._request(
            "POST", f"/sites/{site_id}/deploys", content=data, headers={"Content-Type": "application/zip"}
        )
        self._raise(response, "mengunggah deploy")
        deploy = response.json()
        deploy_id = str(deploy["id"])
        deadline = time.monotonic() + self._timeout
        while deploy.get("state") != "ready":
            if deploy.get("state") == "error":
                raise PublishError(
                    f"Deploy Netlify error: {str(deploy.get('error_message', ''))[:200]}", permanent=True
                )
            if time.monotonic() > deadline:
                raise PublishError("Deploy Netlify belum siap sampai batas waktu — coba lagi nanti.")
            self._sleep(self._poll)
            poll = self._request("GET", f"/deploys/{deploy_id}")
            self._raise(poll, "memeriksa status deploy")
            deploy = poll.json()
        url = str(deploy.get("ssl_url") or deploy.get("url") or "")
        return PublishResult(
            deploy_id,
            url,
            False,
            {
                "site_id": site_id,
                "site_name": str(deploy.get("name") or request.site_name),
                "deploy_url": str(deploy.get("deploy_ssl_url") or ""),
                "admin_url": str(deploy.get("admin_url") or ""),
            },
        )


def account(
    token: str, *, api_base: str = "https://api.netlify.com/api/v1", http: httpx.Client | None = None
) -> dict[str, str]:
    """Verifikasi token: `GET /user`. Mengembalikan label akun (nama/slug), tanpa menyimpan token di DB."""
    if not token:
        raise PublishError("NETLIFY_AUTH_TOKEN belum diisi di .env backend.", permanent=True)
    client = http or httpx.Client(timeout=30.0)
    try:
        response = client.get(
            api_base.rstrip("/") + "/user",
            headers={"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT},
        )
    except httpx.HTTPError as exc:
        raise PublishError(f"Netlify tidak dapat dihubungi: {type(exc).__name__}") from exc
    NetlifyAdapter._raise(response, "verifikasi token")  # noqa: SLF001
    data = response.json()
    return {
        "id": str(data.get("id", "")),
        "label": str(data.get("full_name") or data.get("slug") or "Akun Netlify"),
    }
