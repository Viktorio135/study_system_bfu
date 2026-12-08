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


class SentenceTransformerEmbeddings:
    name = "sentence_transformers"

    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "Для провайдера sentence_transformers установите пакет sentence-transformers"
            ) from exc

        try:
            self._model = SentenceTransformer(model_name)
        except Exception as exc:
            raise EmbeddingError(
                f"Не удалось загрузить модель эмбеддингов {model_name}"
            ) from exc

        self.model = model_name
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vectors = self._model.encode(
            texts,
            batch_size=32,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        vector = self._model.encode(
            [text],
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vector, dtype=np.float32)


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    provider = settings.embedding_provider.strip().lower()
    if provider == "hashing":
        return HashingEmbeddings(settings.embedding_dim)
    if provider in {"sentence_transformers", "sentence-transformers"}:
        return SentenceTransformerEmbeddings(settings.embedding_model)
    raise EmbeddingError(f"Неизвестный провайдер эмбеддингов: {settings.embedding_provider}")
