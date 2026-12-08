from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import Lab
from app.providers.deterministic import synthesize_questions
from app.providers.llm import LLMError, LLMRequest
from app.services.preprocessing import PreprocessError, preprocess_lab

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает, что алгоритм состоит из отдельных шагов. "
    "Определённость требует однозначного понимания каждой команды. "
    "Результативность гарантирует получение результата за конечное число шагов. "
    "Массовость означает применимость алгоритма к классу однотипных задач."
)


def create_lab(client: TestClient, count: int = 3) -> dict:
    response = client.post(
        "/api/labs",
        json={
            "number": 1,
            "title": "Алгоритмы",
            "main_questions_count": count,
            "max_followups": 2,
        },
    )
    assert response.status_code == 201
    return response.json()


def upload_manual(
    client: TestClient,
    lab_id: int,
    local_only: bool = False,
) -> dict:
    data = {"title": "Методичка", "lab_id": str(lab_id)}
    if local_only:
        data["local_only"] = "true"
    response = client.post(
        "/api/manuals",
        files={"file": ("manual.txt", MANUAL_TEXT.encode("utf-8"), "text/plain")},
        data=data,
    )
    assert response.status_code == 201
    return response.json()


class FlakyProvider:
    name = "stub"
    model = "stub-flaky"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, request: LLMRequest) -> str:
        self.calls += 1
        if self.calls == 1:
            return "это не json"
        return json.dumps(
            synthesize_questions(request.context, request.count),
            ensure_ascii=False,
        )


class FailingProvider:
    name = "stub"
    model = "stub-failing"

    def complete(self, request: LLMRequest) -> str:
        raise LLMError("сервис недоступен")


def test_mock_questions_use_terms_not_arbitrary_excerpts():
    from app.providers.deterministic import synthesize_questions

    context = (
        "Алгоритм — это точное предписание исполнителю о действиях. "
        "Дискретность означает конечное число шагов. "
        "Массовость означает применимость к классу задач."
    )

    data = synthesize_questions(context, 3)
    texts = [item["text"].casefold() for item in data["questions"]]

    assert len(texts) == 3
    assert all("объясните положение" not in text for text in texts)
    assert any("алгоритм" in text for text in texts)
    assert any("дискретность" in text for text in texts)
    assert all(item["reference_answer"] for item in data["questions"])


def test_preprocess_ignores_toc_and_uses_definitions(client: TestClient):
    lab = create_lab(client, count=1)
    content = (
        "Содержание\n"
        "Введение ........ 3\n"
        "Глава 1 ........ 5\n"
        "Заключение ........ 9\n"
        "\n"
        "Алгоритм — это точное предписание исполнителю о действиях. "
        "Дискретность означает конечное число шагов.\n"
    )

    response = client.post(
        "/api/manuals",
        files={"file": ("manual.txt", content.encode("utf-8"), "text/plain")},
        data={"title": "С оглавлением", "lab_id": str(lab["id"])},
    )
    assert response.status_code == 201

    result = client.post(f"/api/labs/{lab['id']}/preprocess")
    assert result.status_code == 200
    assert result.json()["generated"] == 1

    questions = client.get(f"/api/labs/{lab['id']}/questions").json()["items"]
    text = questions[0]["text"].casefold()
    assert "содержание" not in text
    assert "оглавление" not in text
    assert "алгоритм" in text or "дискретность" in text


def test_preprocess_generates_questions_and_is_idempotent(client: TestClient):
    lab = create_lab(client, count=3)
    upload_manual(client, lab["id"])

    response = client.post(f"/api/labs/{lab['id']}/preprocess")
    assert response.status_code == 200
    result = response.json()
    assert result["generated"] == 3
    assert result["total_questions"] == 3
    assert result["provider"] == "mock"
    assert result["fallback_used"] is False
    assert result["warning"] is None

    questions = client.get(f"/api/labs/{lab['id']}/questions").json()["items"]
    assert len(questions) == 3
    for question in questions:
        assert question["source"] == "llm"
        assert question["reference_answer"]
        assert question["criteria"]["keywords"]

    again = client.post(f"/api/labs/{lab['id']}/preprocess").json()
    assert again["generated"] == 0
    assert again["total_questions"] == 3


def test_preprocess_respects_teacher_questions_and_force(client: TestClient):
    lab = create_lab(client, count=3)
    upload_manual(client, lab["id"])

    for text in ("Что такое алгоритм?", "Что такое дискретность?"):
        assert (
            client.post(
                f"/api/labs/{lab['id']}/questions", json={"text": text}
            ).status_code
            == 201
        )

    result = client.post(f"/api/labs/{lab['id']}/preprocess").json()
    assert result["generated"] == 1
    assert result["total_questions"] == 3

    items = client.get(f"/api/labs/{lab['id']}/questions").json()["items"]
    assert sum(1 for item in items if item["source"] == "teacher") == 2

    forced = client.post(
        f"/api/labs/{lab['id']}/preprocess", params={"force": "true"}
    ).json()
    assert forced["generated"] == 1
    assert forced["total_questions"] == 3

    items = client.get(f"/api/labs/{lab['id']}/questions").json()["items"]
    assert sum(1 for item in items if item["source"] == "teacher") == 2
    assert sum(1 for item in items if item["source"] == "llm") == 1


def test_preprocess_without_materials_returns_400(client: TestClient):
    lab = create_lab(client)

    response = client.post(f"/api/labs/{lab['id']}/preprocess")
    assert response.status_code == 400
    assert "Нет материалов" in response.json()["detail"]


def test_preprocess_retries_invalid_json(client: TestClient, session, storage_settings):
    lab_data = create_lab(client, count=2)
    upload_manual(client, lab_data["id"])
    lab = session.get(Lab, lab_data["id"])

    provider = FlakyProvider()
    outcome = preprocess_lab(session, storage_settings, lab, provider=provider)

    assert provider.calls == 2
    assert outcome.generated == 2
    assert outcome.fallback_used is False


def test_preprocess_falls_back_when_llm_unavailable(
    client: TestClient, session, storage_settings
):
    lab_data = create_lab(client, count=2)
    upload_manual(client, lab_data["id"])
    lab = session.get(Lab, lab_data["id"])

    outcome = preprocess_lab(
        session, storage_settings, lab, provider=FailingProvider()
    )

    assert outcome.generated == 2
    assert outcome.fallback_used is True
    assert outcome.warning

    questions = client.get(f"/api/labs/{lab_data['id']}/questions").json()["items"]
    assert len(questions) == 2
    assert all(question["source"] == "llm" for question in questions)


def test_external_llm_disabled_by_default(
    client: TestClient, session, storage_settings
):
    lab_data = create_lab(client, count=2)
    upload_manual(client, lab_data["id"])
    lab = session.get(Lab, lab_data["id"])

    settings = Settings(
        storage_dir=storage_settings.storage_dir,
        llm_provider="external",
        allow_external_llm=False,
    )

    with pytest.raises(PreprocessError, match="Внешние LLM отключены"):
        preprocess_lab(session, settings, lab)


def test_external_llm_blocked_for_local_only_material(
    client: TestClient, session, storage_settings
):
    lab_data = create_lab(client, count=2)
    manual = upload_manual(client, lab_data["id"], local_only=True)
    assert manual["local_only"] is True
    lab = session.get(Lab, lab_data["id"])

    settings = Settings(
        storage_dir=storage_settings.storage_dir,
        llm_provider="external",
        allow_external_llm=True,
    )

    with pytest.raises(PreprocessError, match="локальные"):
        preprocess_lab(session, settings, lab)
