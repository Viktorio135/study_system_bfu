from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Answer,
    Attempt,
    Manual,
    ManualChunk,
    Question,
    lab_manuals,
)
from app.providers.embeddings import EmbeddingError
from app.services import rag

logger = logging.getLogger(__name__)

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rag-prefetch")
_PENDING: dict[tuple[str, int, int], Future] = {}


def _fallback_context(session: Session, lab_id: int) -> str:
    chunks = session.scalars(
        select(ManualChunk)
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab_id)
        .order_by(ManualChunk.manual_id, ManualChunk.chunk_index)
        .limit(5)
    )
    return "\n\n".join(chunk.text for chunk in chunks)


def _prepare(
    session: Session,
    settings: Settings,
    attempt_id: int,
    answer_id: int,
) -> str | None:
    answer = session.get(Answer, answer_id)
    if answer is None:
        return None
    attempt = session.get(Attempt, attempt_id)
    if attempt is None:
        return None

    parent = None
    if answer.is_followup and answer.parent_answer_id:
        parent = session.get(Answer, answer.parent_answer_id)
    main = parent or answer
    question = session.get(Question, main.question_id) if main.question_id else None

    query = " ".join(
        part
        for part in (
            main.question_text,
            (question.reference_answer if question else "") or "",
            (parent.recognized_text if parent else "") or "",
        )
        if part
    )
    try:
        results = rag.search(session, settings, attempt.lab_id, query, k=4)
        if results:
            return "\n\n".join(result.text for result in results)
    except (rag.RagError, EmbeddingError):
        pass
    return _fallback_context(session, attempt.lab_id)


def submit(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    answer_id: int,
) -> None:
    attempt_id = attempt.id
    key = (str(settings.db_url or settings.db_path), attempt_id, answer_id)
    if key in _PENDING:
        return
    bind = session.get_bind()
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(
        bind=bind,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    def run() -> str | None:
        try:
            with factory() as local_session:
                return _prepare(local_session, settings, attempt_id, answer_id)
        except Exception:
            logger.exception("Не удалось выполнить предварительный RAG-поиск")
            return None

    _PENDING[key] = _EXECUTOR.submit(run)


def take(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    answer_id: int,
    timeout: float = 0.3,
) -> str | None:
    future = _PENDING.pop(
        (str(settings.db_url or settings.db_path), attempt.id, answer_id),
        None,
    )
    if future is None:
        return None
    try:
        return future.result(timeout=timeout)
    except Exception:
        return None
