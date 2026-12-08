from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Answer,
    Attempt,
    AttemptStatus,
    Lab,
    Manual,
    ManualChunk,
    ManualFormat,
    ManualStatus,
    Question,
    QuestionSource,
    Setting,
    Student,
)
from app.db.seed import seed_demo_data


def test_student_full_name(student: Student):
    assert student.full_name == "Иванов Иван Иванович"
    assert student.created_at is not None


def test_lab_defaults(session: Session):
    lab = Lab(number=7, title="Тестовая лаба")
    session.add(lab)
    session.commit()
    session.refresh(lab)

    assert lab.main_questions_count == 3
    assert lab.max_followups == 2


def test_student_duplicate_rejected(session: Session, student: Student):
    session.add(
        Student(
            last_name="Иванов",
            first_name="Иван",
            middle_name="Иванович",
            group_name="ИУ7-11Б",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_lab_question_count_constraint(session: Session):
    session.add(Lab(number=9, title="Плохая лаба", main_questions_count=0))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_manual_with_chunks_linked_to_lab(session: Session, lab: Lab):
    manual = Manual(
        title="Методичка к лабе 1",
        original_name="manual.pdf",
        stored_path="storage/manuals/manual.pdf",
        format=ManualFormat.pdf,
        status=ManualStatus.uploaded,
        size_bytes=1024,
    )
    manual.chunks = [
        ManualChunk(chunk_index=0, text="Первый чанк", page=1),
        ManualChunk(chunk_index=1, text="Второй чанк", page=2, heading="Раздел 2"),
    ]
    manual.labs.append(lab)
    session.add(manual)
    session.commit()
    session.expire_all()

    loaded = session.get(Manual, manual.id)
    assert loaded is not None
    assert [chunk.chunk_index for chunk in loaded.chunks] == [0, 1]
    assert loaded.labs[0].number == 1
    assert session.scalar(select(func.count(ManualChunk.id))) == 2


def test_question_criteria_json_roundtrip(session: Session, lab: Lab):
    question = Question(
        lab_id=lab.id,
        text="Что такое алгоритм?",
        reference_answer="Точное предписание исполнителю.",
        criteria={"weight": 1.5, "keywords": ["предписание", "исполнитель"]},
        source=QuestionSource.teacher,
        position=1,
    )
    session.add(question)
    session.commit()
    session.expire_all()

    loaded = session.get(Question, question.id)
    assert loaded is not None
    assert loaded.criteria["keywords"] == ["предписание", "исполнитель"]
    assert loaded.kind.value == "main"


def test_attempt_and_followup_answers(session: Session, student: Student, lab: Lab):
    attempt = Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1)
    main_answer = Answer(
        question_text="Что такое алгоритм?",
        recognized_text="Это последовательность действий.",
        intermediate_grade=4,
    )
    followup = Answer(
        question_text="Какие свойства алгоритма вы знаете?",
        recognized_text="Дискретность и определённость.",
        is_followup=True,
        parent=main_answer,
    )
    attempt.answers.extend([main_answer, followup])
    session.add(attempt)
    session.commit()
    session.expire_all()

    loaded = session.get(Attempt, attempt.id)
    assert loaded is not None
    assert loaded.status is AttemptStatus.in_progress
    assert len(loaded.answers) == 2

    main = next(answer for answer in loaded.answers if not answer.is_followup)
    followup = next(answer for answer in loaded.answers if answer.is_followup)
    assert followup.parent is not None
    assert followup.parent.id == main.id
    assert [child.id for child in main.children] == [followup.id]


def test_deleting_attempt_cascades_answers(session: Session, student: Student, lab: Lab):
    attempt = Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1)
    attempt.answers.append(Answer(question_text="Вопрос", recognized_text="Ответ"))
    session.add(attempt)
    session.commit()

    session.delete(attempt)
    session.commit()

    assert session.scalar(select(func.count(Answer.id))) == 0
    assert session.scalar(select(func.count(Attempt.id))) == 0


def test_attempt_number_unique_per_student_and_lab(
    session: Session, student: Student, lab: Lab
):
    session.add(Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1))
    session.commit()
    session.add(Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1))

    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_settings_key_value(session: Session):
    session.add(Setting(key="llm.model", value="qwen2.5:7b"))
    session.commit()
    session.expire_all()

    loaded = session.get(Setting, "llm.model")
    assert loaded is not None
    assert loaded.value == "qwen2.5:7b"
    assert loaded.updated_at is not None


def test_seed_is_idempotent(session: Session):
    first = seed_demo_data(session)
    second = seed_demo_data(session)

    assert first == {"students": 3, "labs": 2}
    assert second == {"students": 0, "labs": 0}
    assert session.scalar(select(func.count(Student.id))) == 3
    assert session.scalar(select(func.count(Lab.id))) == 2
