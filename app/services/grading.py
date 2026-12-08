from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Answer, Attempt


def score_to_grade(score: float) -> int:
    if score >= 0.85:
        return 5
    if score >= 0.7:
        return 4
    if score >= 0.5:
        return 3
    return 2


def answer_score(answer: Answer) -> float:
    analysis = answer.analysis or {}
    try:
        value = float(analysis.get("score", 0.0))
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, value))


def _as_text_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def question_score(main_answer: Answer, followups: list[Answer]) -> float:
    weighted = answer_score(main_answer)
    weight = 1.0
    for followup in followups:
        weighted += 0.5 * answer_score(followup)
        weight += 0.5
    return weighted / weight


def compute_final_grade(session: Session, attempt: Attempt) -> tuple[int, str]:
    """Детерминированная итоговая оценка.

    Итог = среднее по основным вопросам, где ответ на уточняющий вопрос
    добавляется с весом 0.5 к весу 1.0 основного ответа.
    Пороги: >=0.85 — 5, >=0.70 — 4, >=0.50 — 3, иначе 2.
    """
    answers = list(
        session.scalars(
            select(Answer)
            .where(Answer.attempt_id == attempt.id)
            .order_by(Answer.id)
        )
    )
    main_answers = [answer for answer in answers if not answer.is_followup]

    if not main_answers:
        return 2, "Ответы отсутствуют."

    question_scores: list[float] = []
    comments: list[str] = []
    demonstrated: list[str] = []
    missing_all: list[str] = []

    for index, main_answer in enumerate(main_answers, start=1):
        followups = [
            answer
            for answer in answers
            if answer.is_followup and answer.parent_answer_id == main_answer.id
        ]

        weighted = answer_score(main_answer)
        weight = 1.0
        for followup in followups:
            weighted += 0.5 * answer_score(followup)
            weight += 0.5

        question_score_value = weighted / weight
        question_scores.append(question_score_value)

        analysis = main_answer.analysis or {}
        feedback = str(analysis.get("feedback") or "").strip()
        missing = _as_text_list(analysis.get("missing_points"))
        shown = _as_text_list(analysis.get("demonstrated"))

        demonstrated.extend(shown)
        missing_all.extend(missing)

        fragment = f"Вопрос {index}: {question_score_value:.2f}"
        if feedback:
            fragment += f" — {feedback}"
        if missing:
            fragment += " Пробелы: " + ", ".join(missing[:5]) + "."
        comments.append(fragment)

    final_score = sum(question_scores) / len(question_scores)
    grade = score_to_grade(final_score)

    demonstrated_text = (
        ", ".join(dict.fromkeys(demonstrated)) or "существенных положений не названо"
    )
    missing_text = (
        ", ".join(dict.fromkeys(missing_all)) or "существенных пробелов не выявлено"
    )

    justification = (
        f"Средневзвешенная оценка ответов: {final_score:.2f}. "
        f"Итоговая оценка: {grade}. "
        f"Продемонстрировано: {demonstrated_text}. "
        f"Пробелы: {missing_text}. "
        + " ".join(comments)
    )
    return grade, justification
