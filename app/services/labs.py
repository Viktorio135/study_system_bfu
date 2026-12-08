from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Lab


def list_labs(session: Session, q: str = "") -> list[Lab]:
    stmt = (
        select(Lab)
        .options(selectinload(Lab.questions), selectinload(Lab.manuals))
        .order_by(Lab.number)
    )
    labs = list(session.scalars(stmt))

    needle = q.strip().casefold()
    if needle:
        labs = [
            lab
            for lab in labs
            if needle in lab.title.casefold() or needle in str(lab.number)
        ]
    return labs
