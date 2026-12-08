from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Lab,
    Manual,
    ManualChunk,
    Question,
    QuestionKind,
    lab_manuals,
)


def lab_readiness(session: Session, lab: Lab) -> tuple[int, int, list[str]]:
    chunk_count = session.scalar(
        select(func.count(ManualChunk.id))
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab.id)
    ) or 0

    question_count = session.scalar(
        select(func.count(Question.id)).where(
            Question.lab_id == lab.id,
            Question.kind == QuestionKind.main,
            Question.is_active.is_(True),
        )
    ) or 0

    issues: list[str] = []
    if chunk_count == 0:
        issues.append("К лабораторной не привязаны обработанные методички.")
    if question_count == 0:
        issues.append("Для лабораторной не подготовлены вопросы.")
    return chunk_count, question_count, issues


def lab_material_issues(session: Session, lab: Lab) -> list[str]:
    return lab_readiness(session, lab)[2]
