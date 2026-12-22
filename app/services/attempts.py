from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Answer, Attempt, AttemptStatus, Lab, utcnow


class AttemptError(Exception):
    pass


def list_attempts(
    session: Session,
    student_id: int | None = None,
    lab_id: int | None = None,
    q: str = "",
    group: str = "",
    status: AttemptStatus | None = None,
    needs_review: bool | None = None,
    sort: str = "date_desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Attempt], int]:
    stmt = select(Attempt).options(
        selectinload(Attempt.student),
        selectinload(Attempt.lab),
    )
    if student_id is not None:
        stmt = stmt.where(Attempt.student_id == student_id)
    if lab_id is not None:
        stmt = stmt.where(Attempt.lab_id == lab_id)
    if status is not None:
        stmt = stmt.where(Attempt.status == status)
    if needs_review is not None:
        stmt = stmt.where(Attempt.needs_review.is_(needs_review))

    attempts = list(session.scalars(stmt))

    needle = q.strip().casefold()
    if needle:
        attempts = [
            attempt
            for attempt in attempts
            if needle in attempt.student.full_name.casefold()
        ]
    if group:
        attempts = [
            attempt
            for attempt in attempts
            if attempt.student.group_name == group
        ]

    if sort == "date_asc":
        attempts.sort(key=lambda attempt: (attempt.datetime_start, attempt.id))
    elif sort == "grade_desc":
        attempts.sort(
            key=lambda attempt: (
                attempt.final_grade is None,
                -(attempt.final_grade or 0),
                attempt.datetime_start,
            )
        )
    elif sort == "grade_asc":
        attempts.sort(
            key=lambda attempt: (
                attempt.final_grade is None,
                attempt.final_grade or 0,
                attempt.datetime_start,
            )
        )
    else:
        attempts.sort(
            key=lambda attempt: (attempt.datetime_start, attempt.id),
            reverse=True,
        )

    total = len(attempts)
    return attempts[offset : offset + limit], total


def lab_stats(session: Session) -> tuple[dict, list[dict]]:
    labs = list(session.scalars(select(Lab).order_by(Lab.number)))
    attempts = list(session.scalars(select(Attempt)))

    by_lab: dict[int, list[Attempt]] = {}
    for attempt in attempts:
        by_lab.setdefault(attempt.lab_id, []).append(attempt)

    completed = [
        attempt for attempt in attempts if attempt.status == AttemptStatus.completed
    ]
    needs_review = sum(1 for attempt in attempts if attempt.needs_review)

    totals = {
        "total_attempts": len(attempts),
        "completed": len(completed),
        "needs_review": needs_review,
    }

    items: list[dict] = []
    for lab in labs:
        lab_attempts = by_lab.get(lab.id, [])
        lab_completed = [
            attempt
            for attempt in lab_attempts
            if attempt.status == AttemptStatus.completed
        ]
        grades = [
            attempt.final_grade
            for attempt in lab_completed
            if attempt.final_grade is not None
        ]
        last_start = max(
            (attempt.datetime_start for attempt in lab_attempts),
            default=None,
        )
        items.append(
            {
                "lab_id": lab.id,
                "lab_number": lab.number,
                "lab_title": lab.title,
                "attempts": len(lab_attempts),
                "completed": len(lab_completed),
                "average_grade": round(sum(grades) / len(grades), 2)
                if grades
                else None,
                "last_attempt_at": last_start,
            }
        )

    return totals, items


def grade_dynamics(
    session: Session,
    student_id: int,
    lab_id: int | None = None,
) -> list[dict]:
    stmt = select(Attempt).where(
        Attempt.student_id == student_id,
        Attempt.status == AttemptStatus.completed,
    )
    if lab_id is not None:
        stmt = stmt.where(Attempt.lab_id == lab_id)
    stmt = stmt.order_by(Attempt.datetime_start, Attempt.id)

    points: list[dict] = []
    for attempt in session.scalars(stmt):
        if attempt.final_grade is None:
            continue
        points.append(
            {
                "attempt_id": attempt.id,
                "attempt_number": attempt.attempt_number,
                "lab_id": attempt.lab_id,
                "datetime_start": attempt.datetime_start,
                "final_grade": attempt.final_grade,
                "manually_corrected": attempt.manually_corrected,
            }
        )
    return points


def list_answers(session: Session, attempt_id: int) -> list[Answer]:
    return list(
        session.scalars(
            select(Answer)
            .where(Answer.attempt_id == attempt_id)
            .order_by(Answer.id)
        )
    )


def apply_correction(
    session: Session,
    attempt: Attempt,
    final_grade: int,
    justification: str | None = None,
) -> Attempt:
    if attempt.status != AttemptStatus.completed:
        raise AttemptError(
            "Скорректировать оценку можно только у завершённой попытки."
        )

    previous = attempt.final_grade
    comment = (justification or "").strip()

    base = (attempt.justification or "").strip()
    note = "Оценка изменена вручную"
    if previous is not None:
        note += f": {previous} → {final_grade}"
    else:
        note += f": {final_grade}"
    note += "."
    if comment:
        note += f" Комментарий: {comment}"

    attempt.justification = f"{base} {note}".strip()
    attempt.final_grade = final_grade
    attempt.manually_corrected = True
    attempt.needs_review = False

    state = dict(attempt.state or {})
    state["manual_correction"] = {
        "at": utcnow().isoformat(),
        "previous_grade": previous,
        "new_grade": final_grade,
        "comment": comment or None,
    }
    attempt.state = state

    attempt.updated_at = utcnow()
    session.commit()
    session.refresh(attempt)
    return attempt
