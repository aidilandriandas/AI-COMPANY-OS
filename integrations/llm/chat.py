"""Antarmuka chat model untuk runtime agent.

Provider:

* ``mock`` / ``mock-alt`` — deterministik, tanpa biaya, keluaran berlabel ``[MOCK ...]``.
* ``anthropic`` — Claude lewat SDK resmi ``anthropic`` (Messages API). API key HANYA dibaca dari
  ``.env`` backend (``ANTHROPIC_API_KEY``); tidak pernah dikirim ke frontend.
* ``gemini`` — Gemini lewat SDK resmi ``google-genai`` (Gemini Developer API). API key HANYA di ``.env``
  backend (``GEMINI_API_KEY``). Harga per model diisi Manager di ``GEMINI_PRICES`` dari halaman harga resmi
  Google; model tanpa harga ditolak agar biaya tidak pernah tercatat 0 secara diam-diam.
* ``ollama`` — model lokal lewat API Ollama di komputer ini (tanpa biaya, tanpa key).

Kesalahan dipetakan ke dua jenis:

* :class:`ProviderUnavailable` — permanen (key salah/kosong, model tidak dikenal, ditolak). Tugas
  berhenti dengan pesan jelas; mengulang tidak akan membantu.
* :class:`ProviderTransient` — sementara (timeout, rate limit, server sibuk, jaringan). Runtime boleh
  mengulang dari checkpoint.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Protocol

from integrations.llm.registry import is_mock_provider


class ProviderError(RuntimeError):
    """Kegagalan provider AI."""


class ProviderUnavailable(ProviderError):
    """Permanen — konfigurasi/izin/model. Tidak ada gunanya diulang."""


class ProviderTransient(ProviderError):
    """Sementara — timeout, rate limit, gangguan jaringan/server. Boleh diulang."""


@dataclass(frozen=True)
class ChatResult:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    mock: bool = True
    cost: float = 0.0


@dataclass(frozen=True)
class LLMConfig:
    """Konfigurasi provider dari `.env` backend. Rahasia tidak pernah keluar dari proses backend."""

    anthropic_api_key: str = ""
    anthropic_base_url: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434"
    timeout_seconds: float = 120.0
    max_output_tokens: int = 16000
    #: `output_config.effort` untuk model Claude yang mendukungnya (kosong = default model)
    anthropic_effort: str = "medium"
    gemini_api_key: str = ""
    gemini_base_url: str = ""
    #: Harga Gemini (USD per 1 juta token: input, output) per model, dari `.env` (GEMINI_PRICES).
    gemini_prices: tuple[tuple[str, float, float], ...] = ()


class ChatModel(Protocol):
    provider: str
    model: str

    def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult: ...


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockChatModel:
    """Model tiruan. `mock` menulis gaya ringkas; `mock-alt` gaya poin — agar pergantian terlihat."""

    def __init__(self, provider: str, model: str) -> None:
        self.provider = provider
        self.model = model or "mock-default"

    def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
        digest = hashlib.sha256(f"{self.provider}|{self.model}|{purpose}|{subject}".encode()).hexdigest()[:6]
        tag = f"[MOCK {self.provider}/{self.model} #{digest}]"
        if purpose == "work":
            body = (
                f"Draf kerja untuk '{subject}': poin utama disusun dari konteks Brain dan catatan langkah "
                "sebelumnya. Ini teks tiruan, bukan hasil model sungguhan."
            )
        elif purpose == "review":
            body = (
                f"Cek mandiri '{subject}': struktur lengkap, tidak ada klaim baru tanpa sumber. "
                "Hasil review tiruan — tetap perlu QC/Manager sesuai workflow."
            )
        elif purpose == "reply":
            body = (
                f"Pesan diterima: '{subject}'. Saya catat di inbox tugas dan pakai pada langkah berikutnya."
            )
        elif purpose == "meeting":
            body = (
                f"Pendapat untuk agenda '{subject}': dari sisi peran saya, pecah jadi langkah kecil dan "
                "cek dulu dengan catatan Brain sebelum dieksekusi. Ini teks tiruan."
            )
        elif purpose == "meeting_summary":
            body = (
                f"Ringkasan rapat '{subject}': peserta sepakat memecah agenda menjadi tugas kecil "
                "yang ditinjau Manager.\nUSUL: Buat tugas tindak lanjut untuk agenda "
                f"'{subject}' dan tinjau hasilnya minggu ini.\n"
                "Ringkasan tiruan — bukan hasil model sungguhan."
            )
        else:
            body = f"{purpose}: {subject}"
        if self.provider == "mock-alt":
            body = "• " + body.replace(". ", ".\n• ")
        text = f"{tag} {body}"
        return ChatResult(
            text=text,
            provider=self.provider,
            model=self.model,
            input_tokens=_tokens(system) + _tokens(prompt),
            output_tokens=_tokens(text),
        )


# --------------------------------------------------------------------------- Anthropic (Claude)

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"

#: Harga API Anthropic first-party (USD per 1 juta token: input, output). Dipakai untuk mencatat biaya
#: di Budget Engine. Model di luar tabel ditolak agar biaya tidak pernah tercatat 0 secara diam-diam.
ANTHROPIC_PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-fable-5-1": (10.0, 50.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-opus-4-7": (5.0, 25.0),
    "claude-opus-4-6": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.0, 5.0),
}

#: Model yang mendukung `fallbacks: "default"` (beta) — bila model utama menolak karena klasifikasi
#: keamanan, API menjalankan ulang permintaan yang sama pada model cadangan dalam satu panggilan.
_FALLBACK_MODELS = frozenset(
    {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
)
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
#: Model yang menerima `output_config.effort`
_EFFORT_MODELS = frozenset(ANTHROPIC_PRICES) - {"claude-haiku-4-5"}


def anthropic_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = ANTHROPIC_PRICES[model]
    return round(input_tokens * price_in / 1_000_000 + output_tokens * price_out / 1_000_000, 6)


class AnthropicChatModel:
    """Claude lewat Messages API (SDK resmi, non-streaming, satu permintaan per langkah)."""

    provider = "anthropic"

    def __init__(
        self, model: str, config: LLMConfig, *, http_client: Any = None, max_retries: int = 2
    ) -> None:
        self.model = (model or "").strip() or DEFAULT_ANTHROPIC_MODEL
        if self.model not in ANTHROPIC_PRICES:
            raise ProviderUnavailable(
                f"Model Anthropic '{self.model}' tidak ada di tabel harga — biaya tidak bisa dicatat. "
                f"Pilih salah satu: {', '.join(sorted(ANTHROPIC_PRICES))}. Tidak ada panggilan API."
            )
        if not config.anthropic_api_key:
            raise ProviderUnavailable(
                "API key Anthropic belum diisi (Settings › Provider AI atau ANTHROPIC_API_KEY di .env). "
                "Tidak ada panggilan API."
            )
        import anthropic

        kwargs: dict[str, Any] = {
            "api_key": config.anthropic_api_key,
            "timeout": config.timeout_seconds,
            "max_retries": max_retries,
        }
        if config.anthropic_base_url:
            kwargs["base_url"] = config.anthropic_base_url
        if http_client is not None:
            kwargs["http_client"] = http_client
        self._client = anthropic.Anthropic(**kwargs)
        self._config = config

    def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
        import anthropic

        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self._config.max_output_tokens,
            "system": system or "You are a helpful assistant.",
            "messages": [{"role": "user", "content": prompt or subject or purpose}],
            "metadata": {"user_id": "aicos-runtime"},
        }
        if self._config.anthropic_effort and self.model in _EFFORT_MODELS:
            params["output_config"] = {"effort": self._config.anthropic_effort}
        try:
            if self.model in _FALLBACK_MODELS:
                response = self._client.beta.messages.create(
                    **params, betas=[_FALLBACK_BETA], fallbacks="default"
                )
            else:
                response = self._client.messages.create(**params)
        except anthropic.AuthenticationError as exc:
            raise ProviderUnavailable("API key Anthropic ditolak (401). Periksa ANTHROPIC_API_KEY.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderUnavailable(
                "API key Anthropic tidak punya izin untuk permintaan ini (403)."
            ) from exc
        except anthropic.NotFoundError as exc:
            raise ProviderUnavailable(f"Model '{self.model}' tidak ditemukan di Anthropic (404).") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderTransient("Anthropic membatasi laju (429) setelah percobaan ulang.") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderUnavailable(f"Permintaan ditolak Anthropic (400): {exc.message}"[:500]) from exc
        except anthropic.APITimeoutError as exc:
            raise ProviderTransient(
                f"Anthropic tidak menjawab dalam {self._config.timeout_seconds:.0f} detik."
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderTransient("Tidak bisa terhubung ke Anthropic (jaringan).") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise ProviderTransient(f"Server Anthropic bermasalah ({exc.status_code}).") from exc
            raise ProviderUnavailable(f"Anthropic menolak permintaan ({exc.status_code}).") from exc

        served = getattr(response, "model", None) or self.model
        usage = response.usage
        input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
        cost = anthropic_cost(
            served if served in ANTHROPIC_PRICES else self.model, input_tokens, output_tokens
        )
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) or "-"
            raise ProviderUnavailable(
                f"Model menolak permintaan ini (refusal, kategori: {category}). Biaya tetap tercatat.",
            ) from _Billed(served, input_tokens, output_tokens, cost)
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if response.stop_reason == "max_tokens":
            text += "\n\n(Terpotong: mencapai batas LLM_MAX_OUTPUT_TOKENS.)"
        return ChatResult(
            text=text,
            provider=self.provider,
            model=served,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            mock=False,
            cost=cost,
        )


class _Billed(Exception):
    """Dilampirkan sebagai `__cause__` saat respons ditolak tapi tetap ditagih."""

    def __init__(self, model: str, input_tokens: int, output_tokens: int, cost: float) -> None:
        super().__init__(model)
        self.model, self.input_tokens, self.output_tokens, self.cost = (
            model,
            input_tokens,
            output_tokens,
            cost,
        )


def billed_usage(exc: BaseException) -> _Billed | None:
    """Pemakaian yang tetap ditagih pada kegagalan (mis. refusal) — agar Budget Engine mencatatnya."""
    cause = exc.__cause__
    return cause if isinstance(cause, _Billed) else None


# --------------------------------------------------------------------------- Gemini (Google)

#: finish_reason yang berarti jawaban diblokir/ditolak (bukan selesai normal)
_GEMINI_BLOCKED = frozenset(
    {
        "SAFETY",
        "PROHIBITED_CONTENT",
        "BLOCKLIST",
        "SPII",
        "RECITATION",
        "IMAGE_SAFETY",
        "MALFORMED_FUNCTION_CALL",
    }
)


#: Versi API yang dipakai dokumentasi resmi Gemini Developer API (fitur & model terbaru ada di sini).
#: SDK memakai `v1` bila tidak diisi; daftar model dan panggilan memakai versi yang sama.
GEMINI_API_VERSION = "v1beta"


def gemini_price(config: LLMConfig, model: str) -> tuple[float, float] | None:
    for name, price_in, price_out in config.gemini_prices:
        if name == model:
            return price_in, price_out
    return None


def gemini_cost(price: tuple[float, float], input_tokens: int, output_tokens: int) -> float:
    return round(input_tokens * price[0] / 1_000_000 + output_tokens * price[1] / 1_000_000, 6)


def _enum_name(value: Any) -> str:
    return str(getattr(value, "name", value) or "")


class GeminiChatModel:
    """Gemini lewat `client.models.generate_content` (SDK resmi google-genai, non-streaming)."""

    provider = "gemini"

    def __init__(self, model: str, config: LLMConfig, *, httpx_client: Any = None, attempts: int = 3) -> None:
        self.model = (model or "").strip()
        if not self.model:
            raise ProviderUnavailable("Model Gemini belum diisi (mis. nama model dari Google AI Studio).")
        price = gemini_price(config, self.model)
        if price is None:
            raise ProviderUnavailable(
                f"Harga model Gemini '{self.model}' belum diisi (Settings › Provider AI, atau GEMINI_PRICES "
                "di .env) — biaya tidak bisa dicatat. Salin harga input/output per 1 juta token dari halaman "
                "harga resmi Google. Tidak ada panggilan API."
            )
        if not config.gemini_api_key:
            raise ProviderUnavailable(
                "API key Gemini belum diisi (Settings › Provider AI atau GEMINI_API_KEY di .env). "
                "Tidak ada panggilan API."
            )
        from google import genai
        from google.genai import types

        options: dict[str, Any] = {
            "api_version": GEMINI_API_VERSION,
            "timeout": int(config.timeout_seconds * 1000),  # milidetik
            # ulangi 429/5xx/timeout jaringan beberapa kali sebelum dianggap gagal sementara
            "retry_options": types.HttpRetryOptions(attempts=attempts),
        }
        if config.gemini_base_url:
            options["base_url"] = config.gemini_base_url
        if httpx_client is not None:
            options["httpx_client"] = httpx_client
        self._client = genai.Client(api_key=config.gemini_api_key, http_options=types.HttpOptions(**options))
        self._price = price
        self._config = config

    def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
        import httpx
        import httpx2
        from google.genai import errors, types

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt or subject or purpose,
                config=types.GenerateContentConfig(
                    system_instruction=system or None, max_output_tokens=self._config.max_output_tokens
                ),
            )
        except errors.APIError as exc:
            code = int(exc.code or 0)
            detail = (exc.message or exc.status or "")[:300]
            if code == 429 or code >= 500:
                raise ProviderTransient(f"Gemini sementara tidak tersedia ({code}): {detail}") from exc
            if code in (401, 403):
                raise ProviderUnavailable(
                    f"API key Gemini ditolak ({code}). Periksa GEMINI_API_KEY."
                ) from exc
            if code == 404:
                raise ProviderUnavailable(
                    f"Model Gemini '{self.model}' tidak ditemukan atau tidak bisa dipakai untuk chat (404). "
                    f"Pesan Google: {detail} — coba model lain."
                ) from exc
            raise ProviderUnavailable(f"Gemini menolak permintaan ({code}): {detail}") from exc
        except (httpx.TimeoutException, httpx2.TimeoutException) as exc:
            raise ProviderTransient(
                f"Gemini tidak menjawab dalam {self._config.timeout_seconds:.0f} detik."
            ) from exc
        except (httpx.HTTPError, httpx2.HTTPError) as exc:
            raise ProviderTransient("Tidak bisa terhubung ke Gemini (jaringan).") from exc

        usage = response.usage_metadata
        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        # token "thinking" ikut dihitung sebagai output (biaya dicatat konservatif)
        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0) + int(
            getattr(usage, "thoughts_token_count", 0) or 0
        )
        cost = gemini_cost(self._price, input_tokens, output_tokens)
        served = getattr(response, "model_version", None) or self.model

        feedback = getattr(response, "prompt_feedback", None)
        block = _enum_name(getattr(feedback, "block_reason", None))
        candidates = response.candidates or []
        finish = _enum_name(getattr(candidates[0], "finish_reason", None)) if candidates else ""
        if block or finish in _GEMINI_BLOCKED or not candidates:
            reason = block or finish or "tanpa kandidat"
            raise ProviderUnavailable(
                f"Gemini memblokir jawaban ({reason}). Biaya tetap tercatat."
            ) from _Billed(served, input_tokens, output_tokens, cost)
        text = (response.text or "").strip()
        if finish == "MAX_TOKENS":
            text += "\n\n(Terpotong: mencapai batas LLM_MAX_OUTPUT_TOKENS.)"
        return ChatResult(
            text=text,
            provider=self.provider,
            model=served,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            mock=False,
            cost=cost,
        )


# --------------------------------------------------------------------------- Ollama (lokal)


class OllamaChatModel:
    """Model lokal lewat API native Ollama (`POST /api/chat`). Tanpa biaya, tanpa key."""

    provider = "ollama"

    def __init__(self, model: str, config: LLMConfig, *, transport: Any = None) -> None:
        self.model = (model or "").strip()
        if not self.model:
            raise ProviderUnavailable("Model Ollama belum diisi (mis. 'llama3.2'). Tidak ada panggilan.")
        self._base = config.ollama_base_url.rstrip("/")
        self._timeout = config.timeout_seconds
        self._max_tokens = config.max_output_tokens
        self._transport = transport

    def generate(self, *, system: str, prompt: str, purpose: str, subject: str) -> ChatResult:
        import httpx

        body = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system or ""},
                {"role": "user", "content": prompt or subject or purpose},
            ],
            "options": {"num_predict": self._max_tokens},
        }
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                response = client.post(f"{self._base}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderTransient(f"Ollama tidak menjawab dalam {self._timeout:.0f} detik.") from exc
        except httpx.HTTPError as exc:
            raise ProviderTransient(
                f"Ollama tidak bisa dihubungi di {self._base}. Pastikan `ollama serve` berjalan."
            ) from exc
        if response.status_code == 404:
            raise ProviderUnavailable(
                f"Model Ollama '{self.model}' belum diunduh. Jalankan: ollama pull {self.model}"
            )
        if response.status_code >= 500:
            raise ProviderTransient(f"Ollama error ({response.status_code}).")
        if response.status_code >= 400:
            raise ProviderUnavailable(f"Ollama menolak permintaan ({response.status_code}).")
        data = response.json()
        text = ((data.get("message") or {}).get("content") or "").strip()
        return ChatResult(
            text=text,
            provider=self.provider,
            model=self.model,
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
            mock=False,
            cost=0.0,
        )


def get_chat_model(provider: str, model: str, config: LLMConfig | None = None) -> ChatModel:
    name = (provider or "").strip().lower()
    if is_mock_provider(name):
        return MockChatModel(name, model)
    if name == "anthropic":
        return AnthropicChatModel(model, config or LLMConfig())
    if name == "gemini":
        return GeminiChatModel(model, config or LLMConfig())
    if name == "ollama":
        return OllamaChatModel(model, config or LLMConfig())
    raise ProviderUnavailable(
        f"Provider '{provider}' belum diimplementasikan. Tidak ada panggilan API yang dilakukan."
    )
