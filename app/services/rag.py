from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Manual, ManualChunk, lab_manuals, utcnow
from app.providers.embeddings import (
    EmbeddingProvider,
    create_embedding_provider,
)

logger = logging.getLogger(__name__)

INDEX_VERSION = 1
BATCH_SIZE = 32


class RagError(Exception):
    pass


class RagIndexError(RagError):
    pass


@dataclass
class IndexInfo:
    exists: bool
    chunk_count: int
    actual_chunk_count: int
    built_at: datetime | None
    provider: str
    model: str
    dim: int | None
    stale: bool


@dataclass
class RagResult:
    chunk_id: int
    manual_id: int
    manual_title: str
    score: float
    page: int | None
    section: str | None
    heading: str | None
    text: str


def _paths(settings: Settings, lab_id: int) -> tuple[Path, Path]:
    return (
        settings.indexes_dir / f"lab_{lab_id}.faiss",
        settings.indexes_dir / f"lab_{lab_id}.json",
    )


def _import_faiss():
    try:
        import faiss
    except ImportError as exc:
        raise RagError(
            "Не установлен faiss-cpu. Установите зависимости и повторите."
        ) from exc
    return faiss


def _lab_chunks(session: Session, lab_id: int) -> list[ManualChunk]:
    stmt = (
        select(ManualChunk)
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab_id)
        .order_by(ManualChunk.manual_id, ManualChunk.chunk_index)
    )
    return list(session.scalars(stmt))


def _actual_chunk_count(session: Session, lab_id: int) -> int:
    stmt = (
        select(func.count(ManualChunk.id))
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab_id)
    )
    return session.scalar(stmt) or 0


def _load_meta(meta_path: Path) -> dict | None:
    if not meta_path.exists():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def build_index(session: Session, settings: Settings, lab_id: int) -> IndexInfo:
    provider = create_embedding_provider(settings)
    chunks = _lab_chunks(session, lab_id)

    if not chunks:
        invalidate_lab_index(settings, lab_id)
        return IndexInfo(
            exists=False,
            chunk_count=0,
            actual_chunk_count=0,
            built_at=None,
            provider=provider.name,
            model=provider.model,
            dim=provider.dim,
            stale=False,
        )

    texts = [chunk.text for chunk in chunks]
    matrices = [
        provider.embed_documents(texts[start : start + BATCH_SIZE])
        for start in range(0, len(texts), BATCH_SIZE)
    ]
    matrix = np.vstack(matrices).astype(np.float32)
    if matrix.shape[0] != len(chunks):
        raise RagError("Не удалось построить векторы для всех чанков")

    faiss = _import_faiss()
    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)

    built_at = utcnow()
    meta = {
        "version": INDEX_VERSION,
        "chunk_ids": [chunk.id for chunk in chunks],
        "chunk_count": len(chunks),
        "dim": int(matrix.shape[1]),
        "provider": provider.name,
        "model": provider.model,
        "built_at": built_at.isoformat(),
    }

    index_path, meta_path = _paths(settings, lab_id)
    tmp_index = index_path.with_name(index_path.name + ".tmp")
    tmp_meta = meta_path.with_name(meta_path.name + ".tmp")

    try:
        settings.indexes_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(index, str(tmp_index))
        tmp_meta.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_index, index_path)
        os.replace(tmp_meta, meta_path)
    except Exception as exc:
        logger.exception("Не удалось сохранить индекс лабы %s", lab_id)
        raise RagError("Не удалось сохранить индекс на диск") from exc

    return IndexInfo(
        exists=True,
        chunk_count=len(chunks),
        actual_chunk_count=len(chunks),
        built_at=built_at,
        provider=provider.name,
        model=provider.model,
        dim=int(matrix.shape[1]),
        stale=False,
    )


def get_index_info(session: Session, settings: Settings, lab_id: int) -> IndexInfo:
    provider = create_embedding_provider(settings)
    actual = _actual_chunk_count(session, lab_id)
    index_path, meta_path = _paths(settings, lab_id)
    meta = _load_meta(meta_path)

    if meta is None or not index_path.exists():
        return IndexInfo(
            exists=False,
            chunk_count=0,
            actual_chunk_count=actual,
            built_at=None,
            provider=provider.name,
            model=provider.model,
            dim=provider.dim,
            stale=False,
        )

    indexed = int(meta.get("chunk_count", 0) or 0)
    stale = (
        indexed != actual
        or meta.get("provider") != provider.name
        or meta.get("model") != provider.model
        or meta.get("dim") != provider.dim
        or meta.get("version") != INDEX_VERSION
    )

    return IndexInfo(
        exists=True,
        chunk_count=indexed,
        actual_chunk_count=actual,
        built_at=_parse_datetime(meta.get("built_at")),
        provider=provider.name,
        model=provider.model,
        dim=meta.get("dim"),
        stale=stale,
    )


def search(
    session: Session,
    settings: Settings,
    lab_id: int,
    query: str,
    k: int = 5,
) -> list[RagResult]:
    if not query.strip():
        raise RagError("Поисковый запрос не может быть пустым")
    if k < 1:
        return []

    provider: EmbeddingProvider = create_embedding_provider(settings)
    index_path, meta_path = _paths(settings, lab_id)
    meta = _load_meta(meta_path)
    if meta is None or not index_path.exists():
        raise RagIndexError(
            "Индекс не построен. Постройте индекс в разделе лабораторной работы."
        )

    if (
        meta.get("provider") != provider.name
        or meta.get("model") != provider.model
        or meta.get("dim") != provider.dim
        or meta.get("version") != INDEX_VERSION
    ):
        raise RagIndexError(
            "Индекс построен с другими параметрами эмбеддингов. Перестройте индекс."
        )

    chunk_ids = meta.get("chunk_ids")
    if not isinstance(chunk_ids, list) or not chunk_ids:
        return []

    faiss = _import_faiss()
    try:
        index = faiss.read_index(str(index_path))
    except Exception as exc:
        raise RagError("Не удалось прочитать индекс. Перестройте его.") from exc

    if index.ntotal == 0:
        return []

    matrix = provider.embed_query(query).astype(np.float32)
    if matrix.shape[1] != index.d:
        raise RagIndexError(
            "Размерность эмбеддингов не совпадает с индексом. Перестройте индекс."
        )

    scores, indices = index.search(matrix, min(k, index.ntotal))
    pairs = [
        (int(position), float(score))
        for position, score in zip(indices[0], scores[0], strict=False)
        if position >= 0 and position < len(chunk_ids)
    ]
    if not pairs:
        return []

    mapped_ids = [chunk_ids[position] for position, _ in pairs]
    rows = session.execute(
        select(ManualChunk, Manual.title)
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .where(ManualChunk.id.in_(mapped_ids))
    ).all()
    by_id = {chunk.id: (chunk, title) for chunk, title in rows}

    results: list[RagResult] = []
    for position, score in pairs:
        chunk_id = chunk_ids[position]
        item = by_id.get(chunk_id)
        if item is None:
            continue
        chunk, manual_title = item
        results.append(
            RagResult(
                chunk_id=chunk.id,
                manual_id=chunk.manual_id,
                manual_title=manual_title,
                score=score,
                page=chunk.page,
                section=chunk.section,
                heading=chunk.heading,
                text=chunk.text,
            )
        )
    return results


def delete_index(settings: Settings, lab_id: int) -> bool:
    index_path, meta_path = _paths(settings, lab_id)
    existed = False
    for path in (index_path, meta_path, index_path.with_name(index_path.name + ".tmp"),
                 meta_path.with_name(meta_path.name + ".tmp")):
        if path.exists():
            existed = True
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Не удалось удалить файл индекса %s", path)
    return existed


def invalidate_lab_index(settings: Settings, lab_id: int) -> None:
    delete_index(settings, lab_id)


def invalidate_lab_indexes(settings: Settings, lab_ids: list[int]) -> None:
    for lab_id in lab_ids:
        delete_index(settings, lab_id)
