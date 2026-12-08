from __future__ import annotations

import io
import wave

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import Answer, Attempt, Question, QuestionKind, QuestionSource
from app.services import defense
from app.services.grading import score_to_grade

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает конечное число шагов."
)

Q1_TEXT = "Что такое алгоритм?"
Q1_REF = "Алгоритм — это точное предписание исполнителю."
Q2_TEXT = "Что такое дискретность?"
Q2_REF = "Дискретность означает конечное число шагов."
Q3_TEXT = "Что такое результативность?"
Q3_REF = "Результативность гарантирует получение результата."


def make_wav(seconds: float = 0.2, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def _setup(
    client: TestClient,
    questions: list[tuple[str, str]] | None = None,
    *,
    count: int | None = None,
    with_manual: bool = True,
) -> tuple[dict, dict]:
    questions = questions or [(Q1_TEXT, Q1_REF), (Q2_TEXT, Q2_REF)]

    student = client.post(
        "/api/students",
        json={
            "last_name": "Иванов",
            "first_name": "Иван",
            "middle_name": "Иванович",
            "group_name": "ИУ7-11Б",
        },
    ).json()
    lab = client.post(
        "/api/labs",
        json={
            "number": 1,
            "title": "Алгоритмы",
            "main_questions_count": count or len(questions),
        },
    ).json()

    if with_manual:
        response = client.post(
            "/api/manuals",
            files={
                "file": (
                    "manual.txt",
                    MANUAL_TEXT.encode("utf-8"),
                    "text/plain",
                )
            },
            data={"title": "Методичка", "lab_id": str(lab["id"])},
        )
        assert response.status_code == 201

    for text, reference in questions:
        response = client.post(
            f"/api/labs/{lab['id']}/questions",
            json={"text": text, "reference_answer": reference},
        )
        assert response.status_code == 201

    return student, lab


def _attach_manual(client: TestClient, lab_id: int) -> None:
    response = client.post(
        "/api/manuals",
        files={
            "file": (
                "manual.txt",
                MANUAL_TEXT.encode("utf-8"),
                "text/plain",
            )
        },
        data={"title": f"Методичка {lab_id}", "lab_id": str(lab_id)},
    )
    assert response.status_code == 201


def _add_questions(client: TestClient, lab_id: int, count: int) -> None:
    for index in range(count):
        response = client.post(
            f"/api/labs/{lab_id}/questions",
            json={
                "text": f"Дополнительный вопрос {index + 1}?",
                "reference_answer": f"Эталонный ответ {index + 1}.",
            },
        )
        assert response.status_code == 201


def _start(client: TestClient, student: dict, lab: dict) -> dict:
    response = client.post(
        "/api/defense/start",
        json={"student_id": student["id"], "lab_id": lab["id"]},
    )
    assert response.status_code == 200
    return response.json()


def test_full_defense_cycle(client: TestClient):
    student, lab = _setup(client)
    state = _start(client, student, lab)

    assert state["finished"] is False
    assert state["prompt"]["stage"] == "question"
    assert state["prompt"]["text"] == Q1_TEXT
    assert state["total_questions"] == 2

    attempt_id = state["attempt_id"]

    first = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": Q1_REF},
    )
    assert first.status_code == 200
    first_state = first.json()
    assert first_state["finished"] is False
    assert first_state["prompt"]["text"] == Q2_TEXT

    second = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": Q2_REF},
    )
    assert second.status_code == 200
    final_state = second.json()

    assert final_state["finished"] is True
    assert final_state["final_grade"] == 5
    assert "Средневзвешенная" in final_state["justification"]

    again = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": Q2_REF},
    )
    assert again.status_code == 409


def test_followup_flow(client: TestClient):
    student, lab = _setup(client, count=1)
    state = _start(client, student, lab)
    attempt_id = state["attempt_id"]

    response = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": "не знаю"},
    )
    assert response.status_code == 200
    followup_state = response.json()

    assert followup_state["finished"] is False
    assert followup_state["prompt"]["stage"] == "followup"
    assert followup_state["prompt"]["text"]
    assert followup_state["prompt"]["followup_number"] == 1

    response = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": Q1_REF},
    )
    assert response.status_code == 200
    final_state = response.json()

    assert final_state["finished"] is True
    assert final_state["final_grade"] == 2


def test_audio_answer_uses_asr(client: TestClient):
    student, lab = _setup(client)
    state = _start(client, student, lab)

    response = client.post(
        f"/api/defense/{state['attempt_id']}/answer-audio",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["finished"] is False
    assert body["prompt"]["stage"] == "followup"


def test_start_requires_enough_questions(client: TestClient):
    student, lab = _setup(client, count=3)

    response = client.post(
        "/api/defense/start",
        json={"student_id": student["id"], "lab_id": lab["id"]},
    )
    assert response.status_code == 409
    assert "Недостаточно вопросов" in response.json()["detail"]


def test_start_requires_manual(client: TestClient):
    student, lab = _setup(client, with_manual=False)

    response = client.post(
        "/api/defense/start",
        json={"student_id": student["id"], "lab_id": lab["id"]},
    )
    assert response.status_code == 409
    assert "методички" in response.json()["detail"]


def test_next_attempt_prefers_unused_questions(client: TestClient):
    student, lab = _setup(
        client,
        questions=[(Q1_TEXT, Q1_REF), (Q2_TEXT, Q2_REF), (Q3_TEXT, Q3_REF)],
        count=2,
    )

    first_attempt = _start(client, student, lab)
    attempt_id = first_attempt["attempt_id"]
    client.post(f"/api/defense/{attempt_id}/answer", json={"text": Q1_REF})
    client.post(f"/api/defense/{attempt_id}/answer", json={"text": Q2_REF})

    second_attempt = _start(client, student, lab)
    assert second_attempt["attempt_number"] == 2
    assert second_attempt["prompt"]["text"] == Q3_TEXT


def test_teacher_questions_have_priority(client: TestClient, session):
    student, lab = _setup(
        client,
        questions=[(Q1_TEXT, Q1_REF), (Q2_TEXT, Q2_REF)],
        count=2,
    )

    for index in range(2):
        session.add(
            Question(
                lab_id=lab["id"],
                text=f"Сгенерированный вопрос {index + 1}?",
                kind=QuestionKind.main,
                source=QuestionSource.llm,
                position=0,
            )
        )
    session.commit()

    state = _start(client, student, lab)
    assert state["prompt"]["text"] == Q1_TEXT


def test_question_counts_from_lab_settings(client: TestClient):
    student, lab_one = _setup(
        client,
        questions=[(Q1_TEXT, Q1_REF)],
        count=1,
    )
    assert _start(client, student, lab_one)["total_questions"] == 1

    lab_four = client.post(
        "/api/labs",
        json={"number": 2, "title": "Четыре вопроса", "main_questions_count": 4},
    ).json()
    _attach_manual(client, lab_four["id"])
    _add_questions(client, lab_four["id"], 4)
    assert _start(client, student, lab_four)["total_questions"] == 4

    lab_default = client.post(
        "/api/labs",
        json={"number": 3, "title": "По умолчанию"},
    ).json()
    assert lab_default["main_questions_count"] == 3
    _attach_manual(client, lab_default["id"])
    _add_questions(client, lab_default["id"], 3)
    assert _start(client, student, lab_default)["total_questions"] == 3


def test_abort_attempt(client: TestClient):
    student, lab = _setup(client)
    state = _start(client, student, lab)

    response = client.post(f"/api/defense/{state['attempt_id']}/abort")
    assert response.status_code == 200

    body = response.json()
    assert body["finished"] is True
    assert body["final_grade"] is None
    assert "прервана" in body["justification"]


def test_attempt_not_found(client: TestClient):
    assert client.get("/api/defense/999").status_code == 404
    assert client.post("/api/defense/999/answer", json={"text": "ответ"}).status_code == 404


def test_external_llm_is_not_used_on_defense(
    client: TestClient,
    session,
    storage_settings,
):
    student, lab = _setup(client)
    state = _start(client, student, lab)
    attempt = session.get(Attempt, state["attempt_id"])

    settings = Settings(
        storage_dir=storage_settings.storage_dir,
        llm_provider="external",
        allow_external_llm=True,
    )

    result = defense.submit_answer(session, settings, attempt, "не знаю")
    assert result.finished is False
    assert result.prompt is not None
    assert result.prompt.stage == "followup"

    answers = list(
        session.scalars(select(Answer).where(Answer.attempt_id == attempt.id))
    )
    main_answer = next(answer for answer in answers if not answer.is_followup)
    assert main_answer.analysis is not None
    assert main_answer.analysis["verdict"] == "incorrect"


@pytest.mark.parametrize(
    ("score", "expected"),
    [(0.9, 5), (0.85, 5), (0.75, 4), (0.7, 4), (0.6, 3), (0.5, 3), (0.2, 2)],
)
def test_score_to_grade(score: float, expected: int):
    assert score_to_grade(score) == expected
