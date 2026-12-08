from __future__ import annotations

import pytest

from app.db.models import Answer, Attempt
from app.services.grading import compute_final_grade, score_to_grade


def _add_answer(session, attempt_id: int, score: float, **overrides) -> Answer:
    analysis = {
        "score": score,
        "feedback": overrides.pop("feedback", "комментарий"),
        "missing_points": overrides.pop("missing_points", []),
        "demonstrated": overrides.pop("demonstrated", ["факт"]),
    }
    answer = Answer(
        attempt_id=attempt_id,
        question_text="Вопрос",
        recognized_text="Ответ",
        is_followup=overrides.pop("is_followup", False),
        analysis=analysis,
        **overrides,
    )
    session.add(answer)
    session.flush()
    return answer


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([0.95, 0.9], 5),
        ([0.8, 0.75], 4),
        ([0.6, 0.55], 3),
        ([0.3, 0.2], 2),
    ],
)
def test_final_grade_by_average(session, student, lab, scores, expected):
    attempt = Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1)
    session.add(attempt)
    session.flush()

    for score in scores:
        _add_answer(session, attempt.id, score)

    session.commit()

    grade, justification = compute_final_grade(session, attempt)
    assert grade == expected
    assert "Средневзвешенная" in justification
    assert "Продемонстрировано" in justification


def test_followup_has_weight(session, student, lab):
    attempt = Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1)
    session.add(attempt)
    session.flush()

    main = _add_answer(session, attempt.id, 0.6)
    session.add(
        Answer(
            attempt_id=attempt.id,
            question_text="Уточнение",
            recognized_text="Ответ",
            is_followup=True,
            parent_answer_id=main.id,
            analysis={"score": 1.0},
        )
    )
    session.commit()

    grade, _ = compute_final_grade(session, attempt)
    assert grade == 4


def test_justification_includes_feedback_and_gaps(session, student, lab):
    attempt = Attempt(student_id=student.id, lab_id=lab.id, attempt_number=1)
    session.add(attempt)
    session.flush()

    _add_answer(
        session,
        attempt.id,
        0.4,
        feedback="Ответ неполный",
        missing_points=["дискретность"],
        demonstrated=["алгоритм"],
    )
    session.commit()

    grade, justification = compute_final_grade(session, attempt)
    assert grade == 2
    assert "Ответ неполный" in justification
    assert "дискретность" in justification
    assert "алгоритм" in justification


@pytest.mark.parametrize(
    ("score", "expected"),
    [(1.0, 5), (0.85, 5), (0.7, 4), (0.5, 3), (0.49, 2)],
)
def test_score_to_grade_thresholds(score: float, expected: int):
    assert score_to_grade(score) == expected
