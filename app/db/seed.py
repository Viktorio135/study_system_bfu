from __future__ import annotations

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import SessionLocal, engine
from app.db.models import Lab, Student

DEMO_STUDENTS: list[dict[str, str]] = [
    {
        "last_name": "Иванов",
        "first_name": "Иван",
        "middle_name": "Иванович",
        "group_name": "ИУ7-11Б",
    },
    {
        "last_name": "Петрова",
        "first_name": "Анна",
        "middle_name": "Сергеевна",
        "group_name": "ИУ7-12Б",
    },
    {
        "last_name": "Сидоров",
        "first_name": "Пётр",
        "middle_name": "Алексеевич",
        "group_name": "ИУ7-11Б",
    },
]

DEMO_LABS: list[dict[str, object]] = [
    {
        "number": 1,
        "title": "Основы алгоритмизации и программирования",
        "main_questions_count": 3,
        "max_followups": 2,
    },
    {
        "number": 2,
        "title": "Работа с базами данных",
        "main_questions_count": 3,
        "max_followups": 2,
    },
]


def seed_demo_data(session: Session) -> dict[str, int]:
    created_students = 0
    for item in DEMO_STUDENTS:
        exists = session.scalar(
            select(Student.id).where(
                Student.last_name == item["last_name"],
                Student.first_name == item["first_name"],
                Student.middle_name == item["middle_name"],
                Student.group_name == item["group_name"],
            )
        )
        if exists is None:
            session.add(Student(**item))
            created_students += 1

    created_labs = 0
    for item in DEMO_LABS:
        exists = session.scalar(select(Lab.id).where(Lab.number == item["number"]))
        if exists is None:
            session.add(Lab(**item))
            created_labs += 1

    session.commit()
    return {"students": created_students, "labs": created_labs}


def main() -> int:
    settings = get_settings()
    settings.ensure_dirs()

    if not inspect(engine).has_table("students"):
        print("Схема не найдена. Сначала выполните: alembic upgrade head")
        return 1

    with SessionLocal() as session:
        result = seed_demo_data(session)

    print(f"Добавлено студентов: {result['students']}, лабораторных работ: {result['labs']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
