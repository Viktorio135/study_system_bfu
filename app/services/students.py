from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Student


def filtered_students(session: Session, q: str = "", group: str = "") -> list[Student]:
    stmt = select(Student).order_by(
        Student.last_name,
        Student.first_name,
        Student.middle_name,
    )
    if group:
        stmt = stmt.where(Student.group_name == group)

    items = list(session.scalars(stmt))
    needle = q.strip().casefold()
    if needle:
        items = [student for student in items if needle in student.full_name.casefold()]
    return items


def list_students(
    session: Session,
    q: str = "",
    group: str = "",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Student], int]:
    items = filtered_students(session, q=q, group=group)
    return items[offset : offset + limit], len(items)


def list_groups(session: Session) -> list[str]:
    stmt = select(Student.group_name).distinct().order_by(Student.group_name)
    return list(session.scalars(stmt))
