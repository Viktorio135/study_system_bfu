from __future__ import annotations

from fastapi.testclient import TestClient

from app.providers import llm as llm_provider

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает конечное число шагов."
)
QUESTION = "Что такое алгоритм?"
REFERENCE = "Алгоритм — это точное предписание исполнителю."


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
        json={"number": 1, "title": "Алгоритмы", "main_questions_count": 1},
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
    client.post(
        f"/api/labs/{lab['id']}/questions",
        json={"text": QUESTION, "reference_answer": REFERENCE},
    )
    return student, lab


def test_full_cycle_without_network(client: TestClient, monkeypatch):
    student, lab = _setup(client)

    def blocked(*args, **kwargs):
        raise AssertionError("Сетевой вызов запрещён на этапе защиты")

    monkeypatch.setattr(llm_provider.httpx, "get", blocked)
    monkeypatch.setattr(llm_provider.httpx, "post", blocked)

    index = client.post(f"/api/labs/{lab['id']}/index")
    assert index.status_code == 200
    assert index.json()["exists"] is True

    started = client.post(
        "/api/defense/start",
        json={
            "student_id": student["id"],
            "lab_id": lab["id"],
            "group_name": "ИУ7-11Б",
        },
    )
    assert started.status_code == 200
    attempt_id = started.json()["attempt_id"]

    answered = client.post(
        f"/api/defense/{attempt_id}/answer",
        json={"text": REFERENCE},
    )
    assert answered.status_code == 200

    final = answered.json()
    assert final["finished"] is True
    assert final["final_grade"] == 5
    assert final["justification"]

    protocol = client.get(f"/api/attempts/{attempt_id}/protocol?format=txt")
    assert protocol.status_code == 200
    assert "ПРОТОКОЛ" in protocol.text
