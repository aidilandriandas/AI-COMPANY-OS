from __future__ import annotations

from integrations.llm.registry import provider_status


def test_mock_provider_is_labelled_mock() -> None:
    status = provider_status("ai", "mock")
    assert status.state == "MOCK"
    assert "tidak terhubung" in status.detail


def test_unknown_provider_is_not_reported_as_connected() -> None:
    status = provider_status("ai", "some-real-vendor", has_api_key=True)
    assert status.state == "NOT_IMPLEMENTED"
    assert "Tidak ada panggilan API" in status.detail


def test_empty_provider_is_not_configured() -> None:
    assert provider_status("tts", "").state == "NOT_CONFIGURED"


# ------------------------------------------------------------ provider nyata (transport tiruan)
# Tidak ada panggilan jaringan sungguhan: HTTP dicegat MockTransport.

import json  # noqa: E402

import httpx  # noqa: E402
import httpx2  # noqa: E402
import pytest  # noqa: E402
from anthropic import DefaultHttpxClient  # noqa: E402

from integrations.llm.chat import (  # noqa: E402
    AnthropicChatModel,
    LLMConfig,
    OllamaChatModel,
    ProviderTransient,
    ProviderUnavailable,
    anthropic_cost,
    billed_usage,
    get_chat_model,
)

FAKE_KEY = "sk-ant-test-0000000000"
CFG = LLMConfig(anthropic_api_key=FAKE_KEY, timeout_seconds=5, max_output_tokens=1000)


def _message(stop_reason: str = "end_turn", **extra: object) -> dict[str, object]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": "Halo dari Claude."},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1200, "output_tokens": 300},
        **extra,
    }


def _claude(handler, model: str = "claude-opus-5-5") -> AnthropicChatModel:  # type: ignore[no-untyped-def]
    client = DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return AnthropicChatModel(model, CFG, http_client=client, max_retries=0)


def test_anthropic_success_extracts_text_usage_and_cost() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-api-key") or request.headers.get("authorization")
        seen["beta"] = request.headers.get("anthropic-beta")
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=_message())

    result = _claude(handler).generate(system="Kamu CEO.", prompt="Rencana?", purpose="work", subject="x")
    assert result.text == "Halo dari Claude." and result.mock is False
    assert (result.input_tokens, result.output_tokens) == (1200, 300)
    # $4/1M input + $20/1M output
    assert result.cost == pytest.approx(1200 * 4 / 1e6 + 300 * 20 / 1e6)
    assert result.cost == anthropic_cost("claude-opus-5-5", 1200, 300)
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 1000
    assert body["system"] == "Kamu CEO." and body["messages"][0]["content"] == "Rencana?"
    assert body["fallbacks"] == "default" and body["output_config"] == {"effort": "medium"}
    assert "thinking" not in body  # Opus 5.5: adaptive bawaan; `disabled` akan ditolak
    assert FAKE_KEY in str(seen["key"]) and "server-side-fallback" in str(seen["beta"])


def test_anthropic_errors_are_mapped_permanent_or_transient() -> None:
    def status(code: int):  # type: ignore[no-untyped-def]
        body = {"type": "error", "error": {"type": "x", "message": "nope"}}
        return lambda request: httpx2.Response(code, json=body)

    for code in (400, 401, 403, 404):
        with pytest.raises(ProviderUnavailable):
            _claude(status(code)).generate(system="s", prompt="p", purpose="work", subject="x")
    for code in (429, 500, 529):
        with pytest.raises(ProviderTransient):
            _claude(status(code)).generate(system="s", prompt="p", purpose="work", subject="x")

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("offline", request=request)

    with pytest.raises(ProviderTransient):
        _claude(down).generate(system="s", prompt="p", purpose="work", subject="x")


def test_anthropic_refusal_is_permanent_but_still_billed() -> None:
    refused = _message("refusal", stop_details={"type": "refusal", "category": "cyber", "explanation": "-"})
    with pytest.raises(ProviderUnavailable, match="refusal") as info:
        _claude(lambda r: httpx2.Response(200, json=refused)).generate(
            system="s", prompt="p", purpose="work", subject="x"
        )
    billed = billed_usage(info.value)
    assert billed is not None and billed.cost == anthropic_cost("claude-opus-5-5", 1200, 300)


def test_anthropic_refuses_without_key_or_unknown_model_without_calling() -> None:
    with pytest.raises(ProviderUnavailable, match="ANTHROPIC_API_KEY"):
        get_chat_model("anthropic", "claude-opus-5-5", LLMConfig())
    with pytest.raises(ProviderUnavailable, match="tabel harga"):
        get_chat_model("anthropic", "claude-imaginary-9", CFG)
    # model kosong → default terbaru
    assert get_chat_model("anthropic", "", CFG).model == "claude-opus-5-5"


def test_haiku_45_gets_no_effort_or_fallback() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json={**_message(), "model": "claude-haiku-4-5"})

    result = _claude(handler, "claude-haiku-4-5").generate(system="s", prompt="p", purpose="w", subject="x")
    body = seen["body"]
    assert isinstance(body, dict) and "fallbacks" not in body and "output_config" not in body
    assert result.cost == anthropic_cost("claude-haiku-4-5", 1200, 300)


def test_ollama_local_success_and_errors() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/chat" and body["model"] == "llama3.2" and body["stream"] is False
        return httpx.Response(
            200, json={"message": {"content": "Halo lokal."}, "prompt_eval_count": 50, "eval_count": 7}
        )

    model = OllamaChatModel("llama3.2", CFG, transport=httpx.MockTransport(ok))
    result = model.generate(system="s", prompt="p", purpose="work", subject="x")
    assert (result.text, result.input_tokens, result.output_tokens) == ("Halo lokal.", 50, 7)
    assert result.cost == 0.0
    assert result.mock is False

    missing = OllamaChatModel("llama3.2", CFG, transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(ProviderUnavailable, match="ollama pull"):
        missing.generate(system="s", prompt="p", purpose="work", subject="x")

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderTransient, match="ollama serve"):
        OllamaChatModel("llama3.2", CFG, transport=httpx.MockTransport(down)).generate(
            system="s", prompt="p", purpose="work", subject="x"
        )
    with pytest.raises(ProviderUnavailable):
        get_chat_model("ollama", "", CFG)


def test_real_provider_status_is_honest() -> None:
    assert provider_status("ai", "anthropic").state == "NOT_CONFIGURED"
    assert provider_status("ai", "anthropic", has_api_key=True).state == "CONFIGURED"
    assert provider_status("ai", "ollama").state == "LOCAL"


def test_anthropic_key_is_backend_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.core.config import Settings
    from backend.app.services.ai_credentials import EMPTY
    from backend.app.services.llm import ai_status, llm_config

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    settings = Settings()
    assert llm_config(settings, EMPTY).anthropic_api_key == FAKE_KEY
    assert FAKE_KEY in settings.secret_values()  # disensor dari log
    status = ai_status(settings, "anthropic", EMPTY)
    assert status.state == "CONFIGURED" and FAKE_KEY not in status.detail


# ------------------------------------------------------------ Gemini (transport tiruan)

from integrations.llm.chat import GeminiChatModel, gemini_cost  # noqa: E402

GEMINI_KEY = "AIza-test-000000000000"
# Harga contoh untuk tes, BUKAN harga resmi
GCFG = LLMConfig(
    gemini_api_key=GEMINI_KEY,
    timeout_seconds=5,
    max_output_tokens=800,
    gemini_prices=(("gem-test", 1.0, 4.0),),
)


def _gemini_body(finish: str = "STOP", **extra: object) -> dict[str, object]:
    return {
        "candidates": [
            {"content": {"role": "model", "parts": [{"text": "Halo dari Gemini."}]}, "finishReason": finish}
        ],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 150, "thoughtsTokenCount": 50},
        "modelVersion": "gem-test",
        **extra,
    }


def _gemini(handler) -> GeminiChatModel:  # type: ignore[no-untyped-def]
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return GeminiChatModel("gem-test", GCFG, httpx_client=client, attempts=1)


def test_gemini_success_extracts_text_usage_and_cost() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["path"] = request.url.path
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=_gemini_body())

    result = _gemini(handler).generate(system="Kamu CEO.", prompt="Rencana?", purpose="work", subject="x")
    assert result.text == "Halo dari Gemini." and result.mock is False and result.provider == "gemini"
    # token thinking dihitung sebagai output
    assert (result.input_tokens, result.output_tokens) == (1000, 200)
    assert result.cost == pytest.approx(1000 * 1.0 / 1e6 + 200 * 4.0 / 1e6)
    assert result.cost == gemini_cost((1.0, 4.0), 1000, 200)
    assert str(seen["path"]).endswith("/models/gem-test:generateContent")
    assert seen["key"] == GEMINI_KEY
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["contents"][0]["parts"][0]["text"] == "Rencana?"
    assert body["systemInstruction"]["parts"][0]["text"] == "Kamu CEO."
    assert body["generationConfig"]["maxOutputTokens"] == 800


def test_gemini_errors_are_mapped_permanent_or_transient() -> None:
    def status(code: int, name: str):  # type: ignore[no-untyped-def]
        body = {"error": {"code": code, "message": "nope", "status": name}}
        return lambda request: httpx2.Response(code, json=body)

    for code, name in (
        (400, "INVALID_ARGUMENT"),
        (401, "UNAUTHENTICATED"),
        (403, "PERMISSION_DENIED"),
        (404, "NOT_FOUND"),
    ):
        with pytest.raises(ProviderUnavailable):
            _gemini(status(code, name)).generate(system="s", prompt="p", purpose="work", subject="x")
    for code, name in ((429, "RESOURCE_EXHAUSTED"), (500, "INTERNAL"), (503, "UNAVAILABLE")):
        with pytest.raises(ProviderTransient):
            _gemini(status(code, name)).generate(system="s", prompt="p", purpose="work", subject="x")

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("offline", request=request)

    with pytest.raises(ProviderTransient):
        _gemini(down).generate(system="s", prompt="p", purpose="work", subject="x")


def test_gemini_blocked_answer_is_permanent_but_still_billed() -> None:
    blocked = _gemini_body("SAFETY")
    with pytest.raises(ProviderUnavailable, match="SAFETY") as info:
        _gemini(lambda r: httpx2.Response(200, json=blocked)).generate(
            system="s", prompt="p", purpose="work", subject="x"
        )
    billed = billed_usage(info.value)
    assert billed is not None and billed.cost == gemini_cost((1.0, 4.0), 1000, 200)

    prompt_blocked = {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 10}}
    with pytest.raises(ProviderUnavailable, match="SAFETY"):
        _gemini(lambda r: httpx2.Response(200, json=prompt_blocked)).generate(
            system="s", prompt="p", purpose="work", subject="x"
        )


def test_gemini_refuses_without_key_price_or_model_without_calling() -> None:
    with pytest.raises(ProviderUnavailable, match="GEMINI_API_KEY"):
        get_chat_model("gemini", "gem-test", LLMConfig(gemini_prices=(("gem-test", 1.0, 4.0),)))
    with pytest.raises(ProviderUnavailable, match="GEMINI_PRICES"):
        get_chat_model("gemini", "model-tanpa-harga", GCFG)
    with pytest.raises(ProviderUnavailable, match="belum diisi"):
        get_chat_model("gemini", "", GCFG)
    assert provider_status("ai", "gemini").state == "NOT_CONFIGURED"
    assert provider_status("ai", "gemini", has_api_key=True).state == "CONFIGURED"


def test_gemini_settings_backend_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.core.config import Settings
    from backend.app.services.ai_credentials import EMPTY
    from backend.app.services.llm import ai_status, llm_config

    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("GEMINI_PRICES", '{"gem-test": [1.0, 4.0]}')
    settings = Settings()
    config = llm_config(settings, EMPTY)
    assert config.gemini_api_key == GEMINI_KEY and config.gemini_prices == (("gem-test", 1.0, 4.0),)
    assert GEMINI_KEY in settings.secret_values()
    status = ai_status(settings, "gemini", EMPTY)
    assert status.state == "CONFIGURED" and GEMINI_KEY not in status.detail
    monkeypatch.setenv("GEMINI_PRICES", "bukan json")
    with pytest.raises(ValueError, match="GEMINI_PRICES"):
        Settings()
