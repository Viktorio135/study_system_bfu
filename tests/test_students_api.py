from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.db.models import Attempt, Lab


def make_payload(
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


def test_create_get_and_duplicate(client: TestClient):
    created = client.post("/api/students", json=make_payload())
    assert created.status_code == 201
    body = created.json()
    assert body["full_name"] == "Иванов Иван Иванович"
    assert body["group_name"] == "ИУ7-11Б"

    fetched = client.get(f"/api/students/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    duplicate = client.post("/api/students", json=make_payload())
    assert duplicate.status_code == 409
    assert "уже существует" in duplicate.json()["detail"]


def test_create_validation(client: TestClient):
    response = client.post(
        "/api/students",
        json=make_payload(last_name="   "),
    )
    assert response.status_code == 422
    assert "Фамилия" in response.text


def test_list_search_and_filter(client: TestClient):
    client.post("/api/students", json=make_payload())
    client.post(
        "/api/students",
        json=make_payload("Петрова", "Анна", "Сергеевна", "ИУ7-12Б"),
    )
    client.post(
        "/api/students",
        json=make_payload("Сидоров", "Пётр", "Алексеевич", "ИУ7-11Б"),
    )

    all_students = client.get("/api/students").json()
    assert all_students["total"] == 3

    searched = client.get("/api/students", params={"q": "петрова"}).json()
    assert searched["total"] == 1
    assert searched["items"][0]["last_name"] == "Петрова"

    by_group = client.get("/api/students", params={"group": "ИУ7-11Б"}).json()
    assert by_group["total"] == 2

    groups = client.get("/api/students/groups").json()
    assert groups["items"] == ["ИУ7-11Б", "ИУ7-12Б"]


def test_update_and_delete(client: TestClient):
    created = client.post("/api/students", json=make_payload()).json()

    updated = client.patch(
        f"/api/students/{created['id']}",
        json={"group_name": "ИУ7-13Б"},
    )
    assert updated.status_code == 200
    assert updated.json()["group_name"] == "ИУ7-13Б"

    empty = client.patch(f"/api/students/{created['id']}", json={"last_name": ""})
    assert empty.status_code == 422

    deleted = client.delete(f"/api/students/{created['id']}")
    assert deleted.status_code == 204

    missing = client.get(f"/api/students/{created['id']}")
    assert missing.status_code == 404


def test_delete_student_with_attempt_is_conflict(client: TestClient, session):
    created = client.post("/api/students", json=make_payload()).json()
    lab = Lab(number=1, title="Лаба")
    session.add(lab)
    session.commit()
    session.add(Attempt(student_id=created["id"], lab_id=lab.id, attempt_number=1))
    session.commit()

    response = client.delete(f"/api/students/{created['id']}")
    assert response.status_code == 409
    assert "попытки" in response.json()["detail"]


def test_import_csv_reports_rows_and_keeps_valid(client: TestClient):
    content = (
        "фамилия;имя;отчество;группа\n"
        "Иванов;Иван;Иванович;ИУ7-11Б\n"
        "Петров;Пётр;Петрович;ИУ7-12Б\n"
        "Иванов;Иван;Иванович;ИУ7-11Б\n"
        "Сидоров;;;ИУ7-11Б\n"
    ).encode("utf-8")

    response = client.post(
        "/api/students/import",
        files={"file": ("students.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["imported"] == 2
    assert result["skipped"] == 2
    assert result["total"] == 4
    assert [error["row"] for error in result["errors"]] == [4, 5]

    listed = client.get("/api/students").json()
    assert listed["total"] == 2


def test_import_csv_windows_1251(client: TestClient):
    content = (
        "Фамилия;Имя;Отчество;Группа\n"
        "Иванов;Иван;Иванович;ИУ7-11Б\n"
    ).encode("cp1251")

    response = client.post(
        "/api/students/import",
        files={"file": ("students.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 1
    assert client.get("/api/students").json()["total"] == 1


def test_import_xlsx(client: TestClient):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Фамилия", "Имя", "Отчество", "Группа"])
    sheet.append(["Иванов", "Иван", "Иванович", "ИУ7-11Б"])
    sheet.append(["Петрова", "Анна", "Сергеевна", "ИУ7-12Б"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()

    response = client.post(
        "/api/students/import",
        files={
            "file": (
                "students.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 2
    assert client.get("/api/students").json()["total"] == 2


def test_import_rejects_unknown_extension(client: TestClient):
    response = client.post(
        "/api/students/import",
        files={"file": ("students.txt", b"data", "text/plain")},
    )
    assert response.status_code == 400
    assert "CSV и XLSX" in response.json()["detail"]


def test_import_rejects_missing_headers(client: TestClient):
    content = "Фамилия;Имя;Группа\nИванов;Иван;ИУ7-11Б\n".encode("utf-8")
    response = client.post(
        "/api/students/import",
        files={"file": ("students.csv", content, "text/csv")},
    )
    assert response.status_code == 400
    assert "Отчество" in response.json()["detail"]


def test_export_csv(client: TestClient):
    client.post("/api/students", json=make_payload())
    client.post(
        "/api/students",
        json=make_payload("Петрова", "Анна", "Сергеевна", "ИУ7-12Б"),
    )

    response = client.get("/api/students/export", params={"format": "csv"})
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"\xef\xbb\xbf")

    text = response.content.decode("utf-8-sig")
    assert "Фамилия;Имя;Отчество;Группа" in text
    assert "Иванов;Иван;Иванович;ИУ7-11Б" in text
    assert "Петрова;Анна;Сергеевна;ИУ7-12Б" in text

    filtered = client.get(
        "/api/students/export",
        params={"format": "csv", "q": "петрова"},
    )
    filtered_text = filtered.content.decode("utf-8-sig")
    assert "Петрова" in filtered_text
    assert "Иванов" not in filtered_text


def test_export_xlsx(client: TestClient):
    client.post("/api/students", json=make_payload())

    response = client.get("/api/students/export", params={"format": "xlsx"})
    assert response.status_code == 200

    workbook = load_workbook(io.BytesIO(response.content))
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    workbook.close()

    assert rows[0] == ("Фамилия", "Имя", "Отчество", "Группа")
    assert rows[1] == ("Иванов", "Иван", "Иванович", "ИУ7-11Б")
