"""Antarmuka chat model untuk runtime agent.

Hanya provider MOCK yang tersedia sampai provider asli ditambahkan (Phase 10). Mock bersifat
deterministik, tanpa biaya, dan setiap keluarannya diberi label `[MOCK ...]` agar tidak pernah
terlihat seperti hasil model sungguhan.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from integrations.llm.registry import is_mock_provider


class ProviderUnavailable(RuntimeError):
    """Provider belum diimplementasikan — tidak ada panggilan API yang dilakukan."""


@dataclass(frozen=True)
class ChatResult:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    mock: bool = True
    cost: float = 0.0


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
                f"Ringkasan rapat '{subject}': peserta sepakat memecah agenda menjadi tugas kecil yang ditinjau "
                f"Manager.\nUSUL: Buat tugas tindak lanjut untuk agenda '{subject}' dan tinjau hasilnya minggu "
                "ini.\nRingkasan tiruan — bukan hasil model sungguhan."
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


def get_chat_model(provider: str, model: str) -> MockChatModel:
    name = (provider or "").strip().lower()
    if is_mock_provider(name):
        return MockChatModel(name, model)
    raise ProviderUnavailable(
        f"Provider '{provider}' belum diimplementasikan. Tidak ada panggilan API yang dilakukan."
    )
