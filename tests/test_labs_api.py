from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.models import Attempt, Question


def make_student(
    last_name: str = "Иванов",
    first_name: str = "Иван",
    middle_name: str = "Иванович",
    group_name: str = "ИУ7-11Б",
) -> dict[str, str]:
    return {
        "last_name": last_name,
        "first_name": first_name,
        "middle_name": middle_name,
        "group_name": group_name,
    }


def create_lab(
    client: TestClient,
    number: int = 1,
    title: str = "Алгоритмы",
    **extra: object,
):
    payload: dict[str, object] = {"number": number, "title": title}
    payload.update(extra)
    return client.post("/api/labs", json=payload)


def test_create_lab_defaults_and_list(client: TestClient):
    response = create_lab(client)
    assert response.status_code == 201

    body = response.json()
    assert body["main_questions_count"] == 3
    assert body["max_followups"] == 2
    assert body["question_count"] == 0
    assert body["manuals_count"] == 0

    listed = client.get("/api/labs").json()
    assert listed["total"] == 1
    assert listed["items"][0]["number"] == 1


def test_lab_duplicate_number_and_validation(client: TestClient):
    assert create_lab(client).status_code == 201

    duplicate = create_lab(client)
    assert duplicate.status_code == 409
    assert "номером" in duplicate.json()["detail"]

    invalid_number = create_lab(client, number=0)
    assert invalid_number.status_code == 422

    empty_title = client.post("/api/labs", json={"number": 3, "title": "   "})
    assert empty_title.status_code == 422

    invalid_count = create_lab(client, number=4, main_questions_count=0)
    assert invalid_count.status_code == 422

    invalid_followups = create_lab(client, number=5, max_followups=-1)
    assert invalid_followups.status_code == 422


def test_update_lab_and_conflict(client: TestClient):
    first = create_lab(client, number=1).json()
    second = create_lab(client, number=2).json()

    updated = client.patch(
        f"/api/labs/{first['id']}",
        json={"title": "Новое название", "main_questions_count": 5, "max_followups": 3},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["title"] == "Новое название"
    assert body["main_questions_count"] == 5
    assert body["max_followups"] == 3

    conflict = client.patch(f"/api/labs/{second['id']}", json={"number": 1})
    assert conflict.status_code == 409


def test_list_labs_search(client: TestClient):
    create_lab(client, number=1, title="Алгоритмы")
    create_lab(client, number=2, title="Базы данных")

    by_title = client.get("/api/labs", params={"q": "базы"}).json()
    assert by_title["total"] == 1
    assert by_title["items"][0]["number"] == 2

    by_number = client.get("/api/labs", params={"q": "2"}).json()
    assert by_number["total"] == 1
    assert by_number["items"][0]["title"] == "Базы данных"


def test_question_crud(client: TestClient):
    lab = create_lab(client).json()

    first = client.post(
        f"/api/labs/{lab['id']}/questions",
        json={"text": "Что такое алгоритм?", "reference_answer": "Точное предписание"},
    )
    assert first.status_code == 201
    assert first.json()["source"] == "teacher"
    assert first.json()["kind"] == "main"

    second = client.post(
        f"/api/labs/{lab['id']}/questions",
        json={"text": "Свойства алгоритма?"},
    )
    assert second.status_code == 201

    listed = client.get(f"/api/labs/{lab['id']}/questions").json()
    assert listed["total"] == 2
    assert [item["text"] for item in listed["items"]] == [
        "Что такое алгоритм?",
        "Свойства алгоритма?",
    ]
    assert listed["items"][0]["reference_answer"] == "Точное предписание"

    patched = client.patch(
        f"/api/questions/{first.json()['id']}",
        json={"text": "Дайте определение алгоритма"},
    )
    assert patched.status_code == 200
    assert patched.json()["text"] == "Дайте определение алгоритма"

    deleted = client.delete(f"/api/questions/{second.json()['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/labs/{lab['id']}/questions").json()["total"] == 1


def test_question_validation_and_not_found(client: TestClient):
    lab = create_lab(client).json()

    empty = client.post(f"/api/labs/{lab['id']}/questions", json={"text": "  "})
    assert empty.status_code == 422

    missing = client.post("/api/labs/999/questions", json={"text": "Вопрос"})
    assert missing.status_code == 404

    missing_patch = client.patch("/api/questions/999", json={"text": "Вопрос"})
    assert missing_patch.status_code == 404


def test_import_questions_txt(client: TestClient):
    lab = create_lab(client).json()
    content = (
        "1. Что такое алгоритм?\n"
        "2) Свойства алгоритма\n"
        "\n"
        "Что такое алгоритм?\n"
    ).encode("utf-8")

    response = client.post(
        f"/api/labs/{lab['id']}/questions/import",
        files={"file": ("questions.txt", content, "text/plain")},
    )
    assert response.status_code == 200
    result = response.json()
    assert result == {"imported": 2, "skipped": 1, "total": 3}

    questions = client.get(f"/api/labs/{lab['id']}/questions").json()
    assert [item["text"] for item in questions["items"]] == [
        "Что такое алгоритм?",
        "Свойства алгоритма",
    ]


def test_import_questions_csv_with_answers(client: TestClient):
    lab = create_lab(client).json()
    content = (
        "Вопрос;Ответ\n"
        "Что такое массив?;Набор элементов одного типа\n"
        "Что такое очередь?;\n"
    ).encode("utf-8")

    response = client.post(
        f"/api/labs/{lab['id']}/questions/import",
        files={"file": ("questions.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 2

    questions = client.get(f"/api/labs/{lab['id']}/questions").json()["items"]
    assert questions[0]["reference_answer"] == "Набор элементов одного типа"
    assert questions[1]["reference_answer"] is None


def test_import_questions_csv_without_header(client: TestClient):
    lab = create_lab(client).json()
    content = "Что такое стек?\nЧто такое дек?\n".encode("utf-8")

    response = client.post(
        f"/api/labs/{lab['id']}/questions/import",
        files={"file": ("questions.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 2


def test_import_questions_skips_existing(client: TestClient):
    lab = create_lab(client).json()
    client.post(
        f"/api/labs/{lab['id']}/questions",
        json={"text": "Что такое стек?"},
    )
    content = "Что такое стек?\nЧто такое дек?\n".encode("utf-8")

    response = client.post(
        f"/api/labs/{lab['id']}/questions/import",
        files={"file": ("questions.txt", content, "text/plain")},
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 1
    assert response.json()["skipped"] == 1


def test_import_questions_rejects_unsupported_format(client: TestClient):
    lab = create_lab(client).json()
    response = client.post(
        f"/api/labs/{lab['id']}/questions/import",
        files={"file": ("questions.docx", b"data", "application/msword")},
    )
    assert response.status_code == 400
    assert "TXT и CSV" in response.json()["detail"]


def test_delete_lab_cascades_questions(client: TestClient, session):
    lab = create_lab(client).json()
    question = client.post(
        f"/api/labs/{lab['id']}/questions",
        json={"text": "Что такое алгоритм?"},
    ).json()

    response = client.delete(f"/api/labs/{lab['id']}")
    assert response.status_code == 204

    assert session.get(Question, question["id"]) is None
    assert client.get(f"/api/labs/{lab['id']}").status_code == 404


def test_delete_lab_with_attempt_is_conflict(client: TestClient, session):
    lab = create_lab(client).json()
    student = client.post("/api/students", json=make_student()).json()

    session.add(
        Attempt(student_id=student["id"], lab_id=lab["id"], attempt_number=1)
    )
    session.commit()

    response = client.delete(f"/api/labs/{lab['id']}")
    assert response.status_code == 409
    assert "попытки" in response.json()["detail"]
