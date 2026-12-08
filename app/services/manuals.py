from __future__ import annotations

import logging
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.db.models import (
    Lab,
    Manual,
    ManualChunk,
    ManualFormat,
    ManualStatus,
    utcnow,
)
from app.services.manual_processing import (
    ManualProcessingError,
    build_chunks,
    extract_blocks,
)

logger = logging.getLogger(__name__)

ALLOWED_FORMATS = {
    ".pdf": ManualFormat.pdf,
    ".docx": ManualFormat.docx,
    ".txt": ManualFormat.txt,
}
MAX_MANUAL_SIZE = 50 * 1024 * 1024


class ManualError(Exception):
    pass


def resolve_manual_path(manual: Manual, settings: Settings) -> Path:
    path = Path(manual.stored_path)
    if path.is_absolute():
        return path
    return settings.base_dir / path


def _stored_path(path: Path, settings: Settings) -> str:
    try:
        return str(path.relative_to(settings.base_dir))
    except ValueError:
        return str(path)


def _truncate(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value[:limit]


def _mark_failed(session: Session, manual: Manual, message: str) -> None:
    manual.status = ManualStatus.failed
    manual.error = message
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Не удалось обновить статус методички %s", manual.id)


def process_manual(session: Session, settings: Settings, manual: Manual) -> None:
    path = resolve_manual_path(manual, settings)
    try:
        content = path.read_bytes()
    except OSError:
        _mark_failed(session, manual, "Файл методички не найден")
        return

    try:
        blocks = extract_blocks(manual.original_name, content)
        drafts = build_chunks(blocks)
        if not drafts:
            raise ManualProcessingError("Не удалось выделить текст для индексации")
    except ManualProcessingError as exc:
        _mark_failed(session, manual, str(exc))
        return
    except Exception:
        logger.exception("Ошибка извлечения текста из %s", manual.original_name)
        _mark_failed(session, manual, "Ошибка обработки файла")
        return

    try:
        session.execute(
            delete(ManualChunk).where(ManualChunk.manual_id == manual.id)
        )
        session.add_all(
            [
                ManualChunk(
                    manual_id=manual.id,
                    chunk_index=index,
                    text=draft.text,
                    page=draft.page,
                    section=_truncate(draft.section, 255),
                    heading=_truncate(draft.heading, 255),
                )
                for index, draft in enumerate(drafts)
            ]
        )
        manual.status = ManualStatus.processed
        manual.error = None
        manual.processed_at = utcnow()
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Не удалось сохранить чанки методички %s", manual.id)
        _mark_failed(session, manual, "Не удалось сохранить результаты обработки")


def create_manual(
    session: Session,
    settings: Settings,
    filename: str,
    content: bytes,
    title: str = "",
    lab: Lab | None = None,
    local_only: bool = False,
) -> Manual:
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_FORMATS:
        raise ManualError("Поддерживаются файлы PDF, DOCX и TXT")
    if not content:
        raise ManualError("Файл пуст")
    if len(content) > MAX_MANUAL_SIZE:
        raise ManualError("Файл больше 50 МБ")

    settings.manuals_dir.mkdir(parents=True, exist_ok=True)
    stored = settings.manuals_dir / f"{uuid4().hex}{suffix}"
    try:
        stored.write_bytes(content)
    except OSError as exc:
        raise ManualError("Не удалось сохранить файл") from exc

    manual_title = title.strip() or Path(filename).stem or "Без названия"
    manual = Manual(
        title=manual_title[:200],
        original_name=(Path(filename).name or "manual")[:255],
        stored_path=_stored_path(stored, settings),
        format=ALLOWED_FORMATS[suffix],
        status=ManualStatus.processing,
        local_only=local_only,
        size_bytes=len(content),
    )
    if lab is not None:
        manual.labs.append(lab)

    session.add(manual)
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        stored.unlink(missing_ok=True)
        raise ManualError("Не удалось сохранить методичку") from exc

    process_manual(session, settings, manual)
    return manual


def list_manuals(
    session: Session,
    q: str = "",
    lab_id: int | None = None,
) -> list[Manual]:
    stmt = (
        select(Manual)
        .options(selectinload(Manual.labs))
        .order_by(Manual.created_at.desc(), Manual.id.desc())
    )
    if lab_id is not None:
        stmt = stmt.where(Manual.labs.any(Lab.id == lab_id))

    items = list(session.scalars(stmt))
    needle = q.strip().casefold()
    if needle:
        items = [
            manual
            for manual in items
            if needle in manual.title.casefold()
            or needle in manual.original_name.casefold()
        ]
    return items


def chunk_counts(session: Session, manual_ids: list[int]) -> dict[int, int]:
    if not manual_ids:
        return {}
    rows = session.execute(
        select(ManualChunk.manual_id, func.count(ManualChunk.id))
        .where(ManualChunk.manual_id.in_(manual_ids))
        .group_by(ManualChunk.manual_id)
    ).all()
    return {manual_id: count for manual_id, count in rows}


def chunk_count(session: Session, manual_id: int) -> int:
    return (
        session.scalar(
            select(func.count(ManualChunk.id)).where(
                ManualChunk.manual_id == manual_id
            )
        )
        or 0
    )


def list_chunks(
    session: Session,
    manual_id: int,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ManualChunk], int]:
    total = session.scalar(
        select(func.count(ManualChunk.id)).where(ManualChunk.manual_id == manual_id)
    )
    stmt = (
        select(ManualChunk)
        .where(ManualChunk.manual_id == manual_id)
        .order_by(ManualChunk.chunk_index)
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt)), total or 0


def attach_to_lab(session: Session, manual: Manual, lab: Lab) -> Manual:
    if all(existing.id != lab.id for existing in manual.labs):
        manual.labs.append(lab)
        session.commit()
    return manual


def detach_from_lab(session: Session, manual: Manual, lab: Lab) -> Manual:
    manual.labs = [existing for existing in manual.labs if existing.id != lab.id]
    session.commit()
    return manual


def delete_manual(session: Session, settings: Settings, manual: Manual) -> None:
    path = resolve_manual_path(manual, settings)
    session.delete(manual)
    session.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Не удалось удалить файл методички %s", path)
