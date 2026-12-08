from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Lab, Question, QuestionKind, QuestionSource
from app.services.question_io import QuestionImportError, parse_questions


def list_questions(session: Session, lab_id: int) -> list[Question]:
    stmt = (
        select(Question)
        .where(Question.lab_id == lab_id)
        .order_by(Question.position.is_(None), Question.position, Question.id)
    )
    return list(session.scalars(stmt))


def next_position(session: Session, lab_id: int) -> int:
    max_position = session.scalar(
        select(func.max(Question.position)).where(Question.lab_id == lab_id)
    )
    return (max_position or 0) + 1


def import_questions(
    session: Session,
    lab: Lab,
    filename: str,
    content: bytes,
) -> tuple[int, int, int]:
    parsed = parse_questions(filename, content)

    existing = {
        question.text.strip().casefold()
        for question in session.scalars(
            select(Question).where(Question.lab_id == lab.id)
        )
    }

    position = next_position(session, lab.id)
    imported = 0
    skipped = 0

    for item in parsed:
        key = item.text.casefold()
        if key in existing:
            skipped += 1
            continue

        session.add(
            Question(
                lab_id=lab.id,
                text=item.text,
                reference_answer=item.reference_answer,
                kind=QuestionKind.main,
                source=QuestionSource.teacher,
                position=position,
            )
        )
        position += 1
        imported += 1
        existing.add(key)

    if imported:
        try:
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            raise QuestionImportError("Не удалось сохранить вопросы") from exc

    return imported, skipped, len(parsed)
