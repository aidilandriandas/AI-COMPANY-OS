"""Provider embedding.

Phase 3 hanya memiliki `mock`: embedding *feature hashing* deterministik (tanpa jaringan, tanpa biaya).
Ini menangkap kemiripan kata, BUKAN makna seperti model embedding sungguhan, dan selalu diberi label
`mock-*`. Provider nyata ditambahkan lewat antarmuka yang sama; nama model disimpan bersama setiap
vector sehingga pergantian model memicu re-index.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

_TOKEN_RE = re.compile(r"[0-9a-zà-ÿ]+", re.IGNORECASE)


class EmbeddingProvider(Protocol):
    name: str
    model: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class MockHashEmbedding:
    name = "mock"

    def __init__(self, model: str = "", dimensions: int = 1024) -> None:
        self.model = model.strip() or "mock-hash-v1"
        if not self.model.startswith("mock"):
            self.model = f"mock-{self.model}"
        self.dimensions = dimensions
        # model berbeda -> ruang vector berbeda (mensimulasikan pergantian model)
        self._salt = self.model.encode("utf-8")

    def _bucket(self, feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8, key=self._salt[:64]).digest()
        value = int.from_bytes(digest, "big")
        return value % self.dimensions, 1.0 if (value >> 63) & 1 else -1.0

    def embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = [t.lower() for t in _TOKEN_RE.findall(text)]
        features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]
        for feature in features:
            index, sign = self._bucket(feature)
            vector[index] += sign
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            return vector
        return [v / norm for v in vector]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_one(t) for t in texts]


class EmbeddingNotAvailable(RuntimeError):
    pass


def get_embedding_provider(provider: str, model: str) -> EmbeddingProvider:
    name = (provider or "").strip().lower()
    if name == "mock":
        return MockHashEmbedding(model)
    raise EmbeddingNotAvailable(
        f"Provider embedding '{name or '-'}' belum diimplementasikan. Pencarian keyword tetap berfungsi."
    )
