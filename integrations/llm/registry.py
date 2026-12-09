"""Status provider AI.

Phase 1 hanya mendukung provider `mock`. Provider nyata (dan pemeriksaan koneksinya)
ditambahkan bertahap; sampai saat itu status ditampilkan apa adanya, tidak pernah
seolah-olah terhubung.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ProviderState = Literal["MOCK", "NOT_CONFIGURED", "NOT_IMPLEMENTED"]

SUPPORTED_PROVIDERS: dict[str, set[str]] = {
    "ai": {"mock", "mock-alt"},
    "embedding": {"mock"},
    "search": {"mock"},
    "tts": {"mock"},
    "image": {"mock"},
    "video": {"mock"},
}

#: Provider tiruan. `mock-alt` = mock kedua (gaya keluaran berbeda) untuk menguji ganti provider di
#: tengah tugas tanpa biaya. Keduanya selalu berlabel MOCK di UI.
MOCK_PROVIDERS: frozenset[str] = frozenset({"mock", "mock-alt"})


def is_mock_provider(name: str) -> bool:
    return (name or "").strip().lower() in MOCK_PROVIDERS


@dataclass(frozen=True)
class ProviderStatus:
    kind: str
    provider: str
    state: ProviderState
    detail: str


def provider_status(kind: str, provider: str, has_api_key: bool = False) -> ProviderStatus:
    name = (provider or "").strip().lower()
    if name == "mock" or (name in MOCK_PROVIDERS and name in SUPPORTED_PROVIDERS.get(kind, set())):
        return ProviderStatus(
            kind, name, "MOCK", "Mock provider: tanpa biaya, tidak terhubung ke layanan nyata."
        )
    if not name:
        return ProviderStatus(kind, "", "NOT_CONFIGURED", "Provider belum diisi.")
    if name not in SUPPORTED_PROVIDERS.get(kind, set()):
        key_note = "API key tersedia" if has_api_key else "API key belum diisi"
        return ProviderStatus(
            kind,
            name,
            "NOT_IMPLEMENTED",
            f"Adapter '{name}' belum diimplementasikan ({key_note}). Tidak ada panggilan API yang dilakukan.",
        )
    return ProviderStatus(kind, name, "NOT_CONFIGURED", "Status tidak diketahui.")
