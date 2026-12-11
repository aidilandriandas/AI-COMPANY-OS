"""Provider AI dari Settings: key terenkripsi di backend, tidak pernah dikirim balik; test = daftar model."""

from __future__ import annotations

import json

import httpx
import httpx2
import pytest
from anthropic import DefaultHttpxClient
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.tests.conftest import auth
from integrations.llm.chat import LLMConfig, ProviderTransient, ProviderUnavailable
from integrations.llm.models import ModelInfo, list_models

KEY = "AIza-ui-test-key-1234567890abcd"
ANT_KEY = "sk-ant-ui-test-key-0000000000wxyz"
URL = "/api/v1/settings/ai-providers"


@pytest.fixture(autouse=True)
def _encryption(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENCRYPTION_KEY", "test-encryption-key-" + "y" * 40)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_PRICES", raising=False)
    from backend.app.services import ai_credentials

    ai_credentials.invalidate_cache()


# ------------------------------------------------- deteksi model (transport tiruan, tanpa jaringan)


def test_gemini_list_models_filters_generate_content_and_marks_price() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["path"], seen["key"] = request.url.path, request.headers.get("x-goog-api-key")
        return httpx2.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gem-b",
                        "displayName": "Gem B",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/gem-a",
                        "displayName": "Gem A",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {"name": "models/embed-x", "supportedGenerationMethods": ["embedContent"]},
                ]
            },
        )

    config = LLMConfig(gemini_api_key=KEY, gemini_prices=(("gem-a", 1.0, 2.0),))
    models = list_models("gemini", config, client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    assert models == [ModelInfo("gem-a", "Gem A", True), ModelInfo("gem-b", "Gem B", False)]
    assert str(seen["path"]).endswith("/models") and seen["key"] == KEY


def test_gemini_list_models_errors_never_leak_key() -> None:
    def status(code: int):  # type: ignore[no-untyped-def]
        body = {"error": {"code": code, "message": f"bad {KEY}", "status": "X"}}
        return httpx2.Client(transport=httpx2.MockTransport(lambda r: httpx2.Response(code, json=body)))

    config = LLMConfig(gemini_api_key=KEY)
    with pytest.raises(ProviderUnavailable, match="ditolak") as exc:
        list_models("gemini", config, client=status(400))
    assert KEY not in str(exc.value)
    with pytest.raises(ProviderTransient):
        list_models("gemini", config, client=status(503))
    with pytest.raises(ProviderUnavailable, match="belum diisi"):
        list_models("gemini", LLMConfig())


def test_anthropic_and_ollama_list_models() -> None:
    def ant(request: httpx2.Request) -> httpx2.Response:
        assert ANT_KEY in (request.headers.get("x-api-key", "") + request.headers.get("authorization", ""))
        return httpx2.Response(
            200,
            json={
                "data": [
                    {
                        "id": "claude-x-test",
                        "display_name": "X",
                        "type": "model",
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ],
                "has_more": False,
                "first_id": "claude-x-test",
                "last_id": "claude-x-test",
            },
        )

    client = DefaultHttpxClient(transport=httpx2.MockTransport(ant))
    models = list_models("anthropic", LLMConfig(anthropic_api_key=ANT_KEY), client=client)
    assert models == [ModelInfo("claude-x-test", "X", False)]  # tidak ada di tabel harga → ditandai

    def oll(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})

    models = list_models("ollama", LLMConfig(), client=httpx.MockTransport(oll))
    assert models == [ModelInfo("llama3.2:latest", "llama3.2:latest", None)]

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderTransient, match="ollama serve"):
        list_models("ollama", LLMConfig(), client=httpx.MockTransport(down))


# ------------------------------------------------------------ API Settings


def test_manager_saves_key_encrypted_and_it_is_never_returned(
    db_client: TestClient, manager_token: str, test_database_url: str
) -> None:
    from backend.app.core.config import get_settings
    from backend.app.services.llm import ai_status, llm_config

    view = db_client.get(URL, headers=auth(manager_token)).json()
    assert view["gemini"]["has_key"] is False and view["gemini"]["key_source"] is None

    r = db_client.put(
        f"{URL}/gemini",
        json={"api_key": KEY, "gemini_prices": {"gem-a": [0.5, 2.0]}},
        headers=auth(manager_token),
    )
    assert r.status_code == 200, r.text
    assert KEY not in r.text
    assert r.json()["gemini"] | {} and r.json()["gemini"]["key_source"] == "settings"
    assert r.json()["gemini"]["key_hint"] == "…abcd"
    assert r.json()["gemini"]["prices"]["gem-a"] == [0.5, 2.0]
    assert KEY not in db_client.get(URL, headers=auth(manager_token)).text

    # Di database tersimpan terenkripsi, bukan teks biasa; audit log tanpa key
    from sqlalchemy import create_engine

    engine = create_engine(test_database_url)
    with engine.connect() as conn:
        raw = json.dumps(
            conn.execute(
                text("SELECT value FROM system_settings WHERE key='ai_provider_credentials'")
            ).scalar()
        )
        audit = json.dumps([list(r) for r in conn.execute(text("SELECT details FROM activity_logs"))])
    engine.dispose()
    assert KEY not in raw and "secret" in raw
    assert KEY not in audit and "api_key_set" in audit

    # Dipakai provider (Settings mengalahkan .env)
    settings = get_settings()
    config = llm_config(settings)
    assert config.gemini_api_key == KEY and ("gem-a", 0.5, 2.0) in config.gemini_prices
    assert ai_status(settings, "gemini").state == "CONFIGURED"

    # Hapus key → kembali NOT_CONFIGURED
    r = db_client.put(f"{URL}/gemini", json={"clear_key": True}, headers=auth(manager_token))
    assert r.json()["gemini"]["has_key"] is False
    assert llm_config(settings).gemini_api_key == ""


def test_only_manager_can_change_or_test(db_client: TestClient, operator_token: str) -> None:
    assert db_client.get(URL, headers=auth(operator_token)).status_code == 200
    assert (
        db_client.put(f"{URL}/gemini", json={"api_key": KEY}, headers=auth(operator_token)).status_code == 403
    )
    assert db_client.post(f"{URL}/gemini/test", json={}, headers=auth(operator_token)).status_code == 403


def test_invalid_input_is_rejected(db_client: TestClient, manager_token: str) -> None:
    h = auth(manager_token)
    assert db_client.put(f"{URL}/gemini", json={"api_key": "pendek"}, headers=h).status_code == 422
    assert (
        db_client.put(f"{URL}/gemini", json={"gemini_prices": {"m": [-1, 2]}}, headers=h).status_code == 422
    )
    assert db_client.put(f"{URL}/ollama", json={"ollama_base_url": "ftp://x"}, headers=h).status_code == 422
    assert db_client.put(f"{URL}/openai", json={"api_key": KEY}, headers=h).status_code == 422


def test_test_button_uses_typed_key_and_stores_detected_models(
    db_client: TestClient, manager_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.api import mission_routes

    seen: dict[str, str] = {}

    def fake_list(provider: str, config: LLMConfig) -> list[ModelInfo]:
        seen["key"] = config.gemini_api_key
        return [ModelInfo("gem-a", "Gem A", False)]

    monkeypatch.setattr(mission_routes, "list_models", fake_list)
    r = db_client.post(f"{URL}/gemini/test", json={"api_key": KEY}, headers=auth(manager_token))
    assert r.status_code == 200 and r.json()["ok"] is True
    assert r.json()["models"] == [{"id": "gem-a", "label": "Gem A", "priced": False}]
    assert seen["key"] == KEY and KEY not in r.text
    view = db_client.get(URL, headers=auth(manager_token)).json()
    assert view["gemini"]["models"][0]["id"] == "gem-a" and view["gemini"]["tested_at"]
    assert view["gemini"]["has_key"] is False  # test TIDAK menyimpan key

    def failing(provider: str, config: LLMConfig) -> list[ModelInfo]:
        raise ProviderUnavailable("API key Gemini ditolak Google (400).")

    monkeypatch.setattr(mission_routes, "list_models", failing)
    r = db_client.post(f"{URL}/gemini/test", json={}, headers=auth(manager_token))
    assert r.json() == {"ok": False, "message": "API key Gemini ditolak Google (400).", "models": []}
