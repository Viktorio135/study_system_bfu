from __future__ import annotations

import io
import wave
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.services.identity import (
    extract_group,
    extract_lab_number,
    match_student,
)

STUDENT = SimpleNamespace(
    last_name="Иванов",
    first_name="Иван",
    middle_name="Иванович",
    group_name="ИУ7-11Б",
)
STUDENTS = [STUDENT]
GROUPS = ["ИУ7-11Б", "ИУ7-12Б"]

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает конечное число шагов."
)

IDENTITY_PHRASE = (
    "Иванов Иван Иванович, группа ИУ7-11Б, лабораторная работа номер 1"
)


def make_wav(seconds: float = 0.2, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("лабораторная работа номер 1", 1),
        ("Лабораторная 2.", 2),
        ("лаба 3", 3),
        ("лабу номер четыре", 4),
        ("лабораторную работу номер пять", 5),
        ("первая лабораторная", 1),
        ("седьмая лаба", 7),
        ("лабораторная работа № 8", 8),
        ("работа номер девять", 9),
        ("лабораторная работа номер одиннадцать", 11),
        ("лабораторная работа номер раз", 1),
        ("лабораторная работа номер 123", 123),
        ("лаба 123", 123),
    ],
)
def test_extract_lab_number_phrases(phrase: str, expected: int):
    assert extract_lab_number(phrase) == expected


@pytest.mark.parametrize(
    "phrase",
    [
        "группа ИУ7-11Б",
        "Группа: иу7-11б.",
        "группа ИУ 7 11 Б",
        "группа иу семь одиннадцать б",
        "учебная группа иу семь-одиннадцать-бэ",
        "группы иу711б",
        "моя группа иу 7-11-б, лабораторная 1",
        "група иу7-11б",
        "группа ию7-11б",
        "и у семь одиннадцать бэ",
    ],
)
def test_extract_group_phrases(phrase: str):
    assert extract_group(phrase, GROUPS) == "ИУ7-11Б"


@pytest.mark.parametrize(
    "phrase",
    [
        "Иванов Иван Иванович",
        "иванов иван иванович группа иу7-11б",
        "Иван Иванович Иванов",
        "Иванов Иван Иваныч",
        "Иваноф Иван Иванович",
        "ИВАНОВ ИВАН ИВАНОВИЧ",
        "студент Иванов Иван Иванович группа ИУ7-11Б",
        "Иванов Иван Иванович лабораторная работа номер 1",
    ],
)
def test_match_student_name_phrases(phrase: str):
    student, confidence = match_student(phrase, STUDENTS)

    assert student is STUDENT
    assert confidence >= 0.8


@pytest.mark.parametrize(
    "phrase",
    [
        "Иванов",
        "Иванов Иван",
        "Иванов И. И.",
    ],
)
def test_match_student_rejects_incomplete_name(phrase: str):
    student, _ = match_student(phrase, STUDENTS)
    assert student is None


def test_extract_group_does_not_truncate_digits():
    assert extract_group("группа 123", ["12", "123"]) == "123"
    assert extract_group("группа 123", ["12"]) is None
    assert extract_group("группа 12", ["12", "123"]) == "12"
    assert extract_group("группа 1234", ["123"]) is None


def test_match_student_rejects_unknown_name():
    student, confidence = match_student(
        "Петров Пётр Петрович группа ИУ7-11Б лабораторная 1",
        STUDENTS,
    )
    assert student is None
    assert confidence < 0.8


def _create_setup(
    client: TestClient,
    *,
    with_manual: bool = True,
    with_question: bool = True,
) -> tuple[dict, dict]:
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
        json={"number": 1, "title": "Алгоритмы"},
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

    if with_question:
        response = client.post(
            f"/api/labs/{lab['id']}/questions",
            json={
                "text": "Что такое алгоритм?",
                "reference_answer": "Точное предписание исполнителю.",
            },
        )
        assert response.status_code == 201

    return student, lab


def test_identity_parse_ready(client: TestClient):
    student, lab = _create_setup(client)

    readiness = client.get(f"/api/labs/{lab['id']}/readiness")
    assert readiness.status_code == 200
    assert readiness.json()["ready"] is True
    assert readiness.json()["chunk_count"] > 0
    assert readiness.json()["question_count"] > 0

    response = client.post("/api/identity/parse", json={"text": IDENTITY_PHRASE})
    assert response.status_code == 200
    body = response.json()

    assert body["matched"] is True
    assert body["ready"] is True
    assert body["confidence"] >= 0.8
    assert body["student"]["id"] == student["id"]
    assert body["student"]["full_name"] == "Иванов Иван Иванович"
    assert body["group"] == "ИУ7-11Б"
    assert body["lab_number"] == 1
    assert body["lab"]["id"] == lab["id"]
    assert body["issues"] == []


def test_identity_audio_with_mock_asr(client: TestClient):
    student, lab = _create_setup(client)

    response = client.post(
        "/api/identity/recognize",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["asr_provider"] == "mock"
    assert "Иванов Иван Иванович" in body["recognized_text"]
    assert body["matched"] is True
    assert body["ready"] is True
    assert body["student"]["id"] == student["id"]
    assert body["lab"]["id"] == lab["id"]


def test_identity_student_not_found(client: TestClient):
    _create_setup(client)

    response = client.post(
        "/api/identity/parse",
        json={
            "text": (
                "Петров Пётр Петрович, группа ИУ7-11Б, "
                "лабораторная работа номер 1"
            )
        },
    )
    body = response.json()

    assert body["matched"] is False
    assert body["ready"] is False
    assert any("Студент не найден" in issue for issue in body["issues"])


def test_identity_lab_not_found(client: TestClient):
    _create_setup(client)

    response = client.post(
        "/api/identity/parse",
        json={
            "text": (
                "Иванов Иван Иванович, группа ИУ7-11Б, "
                "лабораторная работа номер 9"
            )
        },
    )
    body = response.json()

    assert body["matched"] is True
    assert body["lab"] is None
    assert body["ready"] is False
    assert any("№9 не найдена" in issue for issue in body["issues"])


def test_identity_requires_manual(client: TestClient):
    _create_setup(client, with_manual=False)

    response = client.post("/api/identity/parse", json={"text": IDENTITY_PHRASE})
    body = response.json()

    assert body["ready"] is False
    assert any("методички" in issue for issue in body["issues"])


def test_identity_allows_auto_questions(client: TestClient):
    _create_setup(client, with_question=False)

    response = client.post("/api/identity/parse", json={"text": IDENTITY_PHRASE})
    body = response.json()

    assert body["ready"] is True
    assert body["issues"] == []


def test_identity_requires_full_name(client: TestClient):
    _create_setup(client)

    response = client.post(
        "/api/identity/parse",
        json={"text": "Иванов, группа ИУ7-11Б, лабораторная работа 1"},
    )
    body = response.json()

    assert body["ready"] is False
    assert body["matched"] is False
    assert any("ФИО" in issue for issue in body["issues"])


def test_identity_requires_group_matching_student(client: TestClient):
    _create_setup(client)
    client.post(
        "/api/students",
        json={
            "last_name": "Петров",
            "first_name": "Пётр",
            "middle_name": "Петрович",
            "group_name": "ИУ7-12Б",
        },
    )

    response = client.post(
        "/api/identity/parse",
        json={
            "text": (
                "Иванов Иван Иванович, группа ИУ7-12Б, "
                "лабораторная работа номер 1"
            )
        },
    )
    body = response.json()

    assert body["ready"] is False
    assert body["matched"] is True
    assert any("группа" in issue.lower() for issue in body["issues"])


def test_identity_empty_text_validation(client: TestClient):
    response = client.post("/api/identity/parse", json={"text": "   "})
    assert response.status_code == 422
