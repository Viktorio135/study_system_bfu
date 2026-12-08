from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["version"]


def test_index_page():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "ИИ-ассистент преподавателя" in response.text


def test_teacher_and_student_pages():
    with TestClient(app) as client:
        teacher = client.get("/teacher")
        student = client.get("/student")
        assert teacher.status_code == 200
        assert student.status_code == 200
        assert "Кабинет преподавателя" in teacher.text
        assert "Защита лабораторной работы" in student.text


def test_unknown_page_returns_html_error():
    with TestClient(app) as client:
        response = client.get("/missing-page")
        assert response.status_code == 404
        assert "text/html" in response.headers["content-type"]


def test_unknown_api_returns_json_error():
    with TestClient(app) as client:
        response = client.get("/api/unknown")
        assert response.status_code == 404
        assert response.json()["code"] == "http_error"
