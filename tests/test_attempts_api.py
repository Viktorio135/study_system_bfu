from __future__ import annotations

import io
import wave

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Answer, Attempt
from app.services import audio_store, defense

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает конечное число шагов."
)

Q1_TEXT = "Что такое алгоритм?"
Q1_REF = "Алгоритм — это точное предписание исполнителю."
Q2_TEXT = "Что такое дискретность?"
Q2_REF = "Дискретность означает конечное число шагов."


def make_wav(seconds: float = 0.2, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def _setup(client: TestClient) -> tuple[dict, dict]:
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
        json={"number": 1, "title": "Алгоритмы", "main_questions_count": 2},
    ).json()

    client.post(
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

    for text, reference in ((Q1_TEXT, Q1_REF), (Q2_TEXT, Q2_REF)):
        client.post(
            f"/api/labs/{lab['id']}/questions",
            json={"text": text, "reference_answer": reference},
        )

    return student, lab


def _completed_attempt(client: TestClient) -> dict:
    student, lab = _setup(client)
    response = client.post(
        "/api/defense/start",
        json={
            "student_id": student["id"],
            "lab_id": lab["id"],
            "group_name": "ИУ7-11Б",
        },
    )
    attempt_id = response.json()["attempt_id"]

    client.post(
        f"/api/defense/{attempt_id}/answer", json={"text": Q1_REF}
    )
    client.post(
        f"/api/defense/{attempt_id}/answer", json={"text": Q2_REF}
    )
    return client.get(f"/api/attempts/{attempt_id}").json()


def test_list_and_detail_attempts(client: TestClient):
    attempt = _completed_attempt(client)

    listed = client.get("/api/attempts").json()
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["id"] == attempt["id"]
    assert item["student_name"] == "Иванов Иван Иванович"
    assert item["group_name"] == "ИУ7-11Б"
    assert item["final_grade"] == 5
    assert item["manually_corrected"] is False
    assert item["needs_review"] is False

    detail = client.get(f"/api/attempts/{attempt['id']}").json()
    assert len(detail["answers"]) == 2
    assert detail["justification"]
    assert detail["answers"][0]["feedback"]


def test_protocol_generated_and_downloadable(client: TestClient, storage_settings):
    attempt = _completed_attempt(client)
    attempt_id = attempt["id"]

    detail = client.get(f"/api/attempts/{attempt_id}").json()
    assert detail["has_protocol"] is True
    assert detail["has_protocol_pdf"] is True
    assert detail["has_audio"] is False

    txt = client.get(f"/api/attempts/{attempt_id}/protocol?format=txt")
    assert txt.status_code == 200
    text = txt.text
    for expected in (
        "ПРОТОКОЛ",
        "Иванов Иван Иванович",
        "ИУ7-11Б",
        Q1_TEXT,
        "Итоговая оценка",
        "ОБОСНОВАНИЕ",
    ):
        assert expected in text

    pdf = client.get(f"/api/attempts/{attempt_id}/protocol?format=pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")

    assert (
        storage_settings.protocols_dir / f"attempt_{attempt_id}.txt"
    ).exists()
    assert (
        storage_settings.protocols_dir / f"attempt_{attempt_id}.pdf"
    ).exists()

    audio = client.get(f"/api/attempts/{attempt_id}/audio?format=wav")
    assert audio.status_code == 404


def test_audio_saved_combined_and_served(
    client: TestClient,
    session,
    storage_settings,
):
    student, lab = _setup(client)
    started = client.post(
        "/api/defense/start",
        json={
            "student_id": student["id"],
            "lab_id": lab["id"],
            "group_name": "ИУ7-11Б",
        },
    ).json()
    attempt_id = started["attempt_id"]

    response = client.post(
        f"/api/defense/{attempt_id}/answer-audio",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.json()["prompt"]["stage"] == "followup"

    client.post(f"/api/defense/{attempt_id}/answer", json={"text": Q1_REF})
    client.post(f"/api/defense/{attempt_id}/answer", json={"text": Q2_REF})

    detail = client.get(f"/api/attempts/{attempt_id}").json()
    assert detail["has_audio"] is True

    answers = list(
        session.scalars(select(Answer).where(Answer.attempt_id == attempt_id))
    )
    audio_answers = [answer for answer in answers if answer.audio_path]
    assert len(audio_answers) == 1

    stored = audio_store.resolve_audio_path(
        audio_answers[0].audio_path,
        storage_settings,
    )
    assert stored is not None and stored.exists()

    folder = storage_settings.audio_dir / f"attempt_{attempt_id}"
    assert (folder / "full.wav").exists()

    wav = client.get(f"/api/attempts/{attempt_id}/audio?format=wav")
    assert wav.status_code == 200
    assert wav.headers["content-type"].startswith("audio/wav")
    assert wav.content

    if detail["has_audio_webm"]:
        webm = client.get(f"/api/attempts/{attempt_id}/audio?format=webm")
        assert webm.status_code == 200
        assert webm.headers["content-type"].startswith("audio/webm")


def test_manual_grade_correction(client: TestClient):
    attempt = _completed_attempt(client)

    response = client.patch(
        f"/api/attempts/{attempt['id']}/grade",
        json={"final_grade": 3, "justification": "Пересмотрено преподавателем"},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["final_grade"] == 3
    assert body["manually_corrected"] is True
    assert body["needs_review"] is False
    assert "изменена вручную" in body["justification"]
    assert "Пересмотрено преподавателем" in body["justification"]
    assert body["manual_correction"]["new_grade"] == 3
    assert body["manual_correction"]["previous_grade"] == 5

    protocol = client.get(f"/api/attempts/{attempt['id']}/protocol?format=txt")
    assert protocol.status_code == 200
    assert "Итоговая оценка: 3" in protocol.text
    assert "Оценка изменена вручную" in protocol.text
    assert "Пересмотрено преподавателем" in protocol.text

    listed = client.get("/api/attempts").json()["items"][0]
    assert listed["final_grade"] == 3
    assert listed["manually_corrected"] is True


def test_correction_validation_and_conflicts(client: TestClient):
    attempt = _completed_attempt(client)

    invalid = client.patch(
        f"/api/attempts/{attempt['id']}/grade",
        json={"final_grade": 1},
    )
    assert invalid.status_code == 422

    missing = client.patch("/api/attempts/999/grade", json={"final_grade": 4})
    assert missing.status_code == 404

    started = client.post(
        "/api/defense/start",
        json={
            "student_id": attempt["student_id"],
            "lab_id": attempt["lab_id"],
            "group_name": "ИУ7-11Б",
        },
    ).json()

    in_progress = client.patch(
        f"/api/attempts/{started['attempt_id']}/grade",
        json={"final_grade": 4},
    )
    assert in_progress.status_code == 409


def test_fallback_marks_attempt_for_review(
    client: TestClient,
    session,
    storage_settings,
    monkeypatch,
):
    student, lab = _setup(client)
    started = client.post(
        "/api/defense/start",
        json={
            "student_id": student["id"],
            "lab_id": lab["id"],
            "group_name": "ИУ7-11Б",
        },
    ).json()

    attempt = session.get(Attempt, started["attempt_id"])
    monkeypatch.setattr(defense, "_create_provider", lambda settings: None)

    defense.submit_answer(session, storage_settings, attempt, "не знаю")

    detail = client.get(f"/api/attempts/{started['attempt_id']}").json()
    assert detail["needs_review"] is True
    assert any(answer["needs_review"] for answer in detail["answers"])
