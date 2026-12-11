"""Test koneksi + deteksi model per provider (tombol "Test & deteksi model" di Settings).

Hanya memanggil endpoint DAFTAR MODEL resmi tiap provider: tidak membuat jawaban, tidak memakai token,
sehingga tidak ada biaya. Key tidak pernah dimasukkan ke pesan error maupun hasil.

- gemini:    SDK `google-genai` → `models.list` (hanya model yang mendukung `generateContent`)
- anthropic: SDK `anthropic`    → `models.list`
- ollama:    API native        → `GET /api/tags` (model yang sudah diunduh di server Ollama)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from integrations.llm.chat import (
    ANTHROPIC_PRICES,
    GEMINI_API_VERSION,
    LLMConfig,
    ProviderTransient,
    ProviderUnavailable,
    gemini_price,
)

DETECTABLE_PROVIDERS = ("anthropic", "gemini", "ollama")
_MAX_MODELS = 300


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    #: True = ada harga; False = belum ada harga (ditolak saat dipakai); None = gratis (lokal)
    priced: bool | None


def _gemini_models(config: LLMConfig, httpx_client: Any) -> list[ModelInfo]:
    import httpx
    import httpx2
    from google import genai
    from google.genai import errors, types

    if not config.gemini_api_key:
        raise ProviderUnavailable("API key Gemini belum diisi.")
    options: dict[str, Any] = {
        "api_version": GEMINI_API_VERSION,
        "timeout": int(min(config.timeout_seconds, 30) * 1000),
        "retry_options": types.HttpRetryOptions(attempts=1),
    }
    if config.gemini_base_url:
        options["base_url"] = config.gemini_base_url
    if httpx_client is not None:
        options["httpx_client"] = httpx_client
    client = genai.Client(api_key=config.gemini_api_key, http_options=types.HttpOptions(**options))
    found: list[ModelInfo] = []
    try:
        for model in client.models.list(config=types.ListModelsConfig(page_size=100)):
            actions = [str(a) for a in (model.supported_actions or [])]
            if actions and "generateContent" not in actions:
                continue  # embedding/AQA dsb. tidak bisa dipakai karyawan AI
            model_id = (model.name or "").removeprefix("models/")
            if not model_id:
                continue
            found.append(
                ModelInfo(
                    model_id, model.display_name or model_id, gemini_price(config, model_id) is not None
                )
            )
            if len(found) >= _MAX_MODELS:
                break
    except errors.APIError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        if code in (400, 401, 403):
            raise ProviderUnavailable(
                f"API key Gemini ditolak Google ({code}). Periksa key di Google AI Studio."
            ) from None
        if code == 429 or code >= 500:
            raise ProviderTransient(f"Google sedang sibuk/menolak sementara ({code}). Coba lagi.") from None
        raise ProviderUnavailable(f"Google menolak permintaan daftar model ({code}).") from None
    except (httpx.HTTPError, httpx2.HTTPError) as exc:
        raise ProviderTransient(f"Server Gemini tidak bisa dihubungi ({type(exc).__name__}).") from None
    return found


def _anthropic_models(config: LLMConfig, http_client: Any) -> list[ModelInfo]:
    import anthropic

    if not config.anthropic_api_key:
        raise ProviderUnavailable("API key Anthropic belum diisi.")
    kwargs: dict[str, Any] = {
        "api_key": config.anthropic_api_key,
        "timeout": min(config.timeout_seconds, 30),
        "max_retries": 0,
    }
    if config.anthropic_base_url:
        kwargs["base_url"] = config.anthropic_base_url
    if http_client is not None:
        kwargs["http_client"] = http_client
    client = anthropic.Anthropic(**kwargs)
    found: list[ModelInfo] = []
    try:
        for model in client.models.list(limit=100):
            found.append(ModelInfo(model.id, model.display_name or model.id, model.id in ANTHROPIC_PRICES))
            if len(found) >= _MAX_MODELS:
                break
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise ProviderUnavailable(f"API key Anthropic ditolak ({exc.status_code}).") from None
    except (anthropic.RateLimitError, anthropic.InternalServerError) as exc:
        raise ProviderTransient(f"Anthropic sedang sibuk ({exc.status_code}). Coba lagi.") from None
    except anthropic.APIStatusError as exc:
        raise ProviderUnavailable(f"Anthropic menolak permintaan daftar model ({exc.status_code}).") from None
    except anthropic.APIConnectionError as exc:
        raise ProviderTransient(f"Server Anthropic tidak bisa dihubungi ({type(exc).__name__}).") from None
    return found


def _ollama_models(config: LLMConfig, transport: Any) -> list[ModelInfo]:
    import httpx

    base = config.ollama_base_url.rstrip("/")
    try:
        with httpx.Client(timeout=min(config.timeout_seconds, 15), transport=transport) as client:
            response = client.get(f"{base}/api/tags")
    except httpx.HTTPError:
        raise ProviderTransient(
            f"Ollama tidak bisa dihubungi di {base}. Pastikan `ollama serve` berjalan."
        ) from None
    if response.status_code >= 400:
        raise ProviderUnavailable(f"Ollama menolak permintaan daftar model ({response.status_code}).")
    models = (response.json() or {}).get("models") or []
    return [
        ModelInfo(str(m.get("name")), str(m.get("name")), None) for m in models[:_MAX_MODELS] if m.get("name")
    ]


def list_models(provider: str, config: LLMConfig, *, client: Any = None) -> list[ModelInfo]:
    """Daftar model yang bisa dipakai dengan kredensial ini. `client` hanya untuk tes (transport tiruan)."""
    name = (provider or "").strip().lower()
    if name == "gemini":
        models = _gemini_models(config, client)
    elif name == "anthropic":
        models = _anthropic_models(config, client)
    elif name == "ollama":
        models = _ollama_models(config, client)
    else:
        raise ProviderUnavailable(f"Provider '{provider}' tidak mendukung deteksi model.")
    return sorted(models, key=lambda m: m.id)
