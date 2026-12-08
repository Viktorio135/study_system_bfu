from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np

from app.config import Settings

_TOKEN_RE = re.compile(r"[0-9a-zа-яё]+", re.IGNORECASE)


class EmbeddingError(Exception):
    pass


class EmbeddingProvider(Protocol):
    name: str
    model: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class HashingEmbeddings:
    """Детерминированные лексические эмбеддинги без внешних моделей."""

    name = "hashing"

    def __init__(self, dim: int = 512):
        if dim < 64:
            raise EmbeddingError("Размерность хеш-эмбеддингов должна быть не меньше 64")
        self.dim = dim
        self.model = f"hashing-{dim}"

    def _tokens(self, text: str) -> list[str]:
        tokens = _TOKEN_RE.findall(text.casefold())
        bigrams = [
            f"{first} {second}"
            for first, second in zip(tokens, tokens[1:], strict=False)
        ]
        return tokens + bigrams

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dim, dtype=np.float32)
        counts: dict[str, int] = {}
        for token in self._tokens(text):
            counts[token] = counts.get(token, 0) + 1

        for token, count in counts.items():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest, "big") % self.dim
            vector[index] += 1.0 + float(np.log(count))

        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector /= norm
        return vector

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vector(text) for text in texts]).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vector(text).reshape(1, -1)


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    return HashingEmbeddings(settings.embedding_dim)
