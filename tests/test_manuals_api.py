from __future__ import annotations

import io

from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas


def create_lab(client: TestClient, number: int = 1, title: str = "Алгоритмы") -> dict:
    return client.post("/api/labs", json={"number": number, "title": title}).json()


def txt_content() -> bytes:
    return (
        "1. Введение\n\n"
        + "Алгоритм — это точное предписание исполнителю. " * 30
        + "\n\n2. Свойства\n\n"
        + "Дискретность означает конечное число шагов. " * 30
    ).encode("utf-8")


def upload_txt(
    client: TestClient,
    title: str = "Методичка",
    lab_id: int | None = None,
):
    data = {"title": title}
    if lab_id is not None:
        data["lab_id"] = str(lab_id)
    return client.post(
        "/api/manuals",
        files={"file": ("manual.txt", txt_content(), "text/plain")},
        data=data,
    )


def pdf_content() -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "Introduction to algorithms")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_upload_txt_processed_with_chunks(client: TestClient, storage_settings):
    lab = create_lab(client)

    response = upload_txt(client, lab_id=lab["id"])
    assert response.status_code == 201

    manual = response.json()
    assert manual["status"] == "processed"
    assert manual["format"] == "txt"
    assert manual["chunk_count"] >= 1
    assert [item["id"] for item in manual["labs"]] == [lab["id"]]

    chunks = client.get(f"/api/manuals/{manual['id']}/chunks").json()
    assert chunks["total"] == manual["chunk_count"]
    assert chunks["items"][0]["text"]
    assert chunks["items"][0]["page"] is None

    assert len(list(storage_settings.manuals_dir.iterdir())) == 1


def test_upload_docx_uses_heading_styles(client: TestClient):
    document = Document()
    document.add_heading("Введение", level=1)
    document.add_paragraph("Алгоритм — это точное предписание исполнителю.")
    document.add_heading("Свойства алгоритма", level=2)
    document.add_paragraph("Дискретность означает конечное число шагов.")
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()

    response = client.post(
        "/api/manuals",
        files={
            "file": (
                "manual.docx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "DOCX методичка"},
    )
    assert response.status_code == 201
    manual = response.json()
    assert manual["status"] == "processed"

    chunks = client.get(f"/api/manuals/{manual['id']}/chunks").json()["items"]
    assert any(chunk["section"] == "Введение" for chunk in chunks)
    assert any(chunk["heading"] == "Свойства алгоритма" for chunk in chunks)


def test_upload_pdf_extracts_pages(client: TestClient):
    response = client.post(
        "/api/manuals",
        files={"file": ("manual.pdf", pdf_content(), "application/pdf")},
        data={"title": "PDF методичка"},
    )
    assert response.status_code == 201
    manual = response.json()
    assert manual["status"] == "processed"

    chunks = client.get(f"/api/manuals/{manual['id']}/chunks").json()["items"]
    assert chunks[0]["page"] == 1
    assert "Introduction" in chunks[0]["text"]


def test_upload_corrupt_pdf_is_marked_failed(client: TestClient):
    response = client.post(
        "/api/manuals",
        files={"file": ("broken.pdf", b"%PDF-1.4 broken", "application/pdf")},
        data={"title": "Битая методичка"},
    )
    assert response.status_code == 201

    manual = response.json()
    assert manual["status"] == "failed"
    assert manual["error"]
    assert manual["chunk_count"] == 0


def test_upload_rejects_unsupported_format(client: TestClient):
    response = client.post(
        "/api/manuals",
        files={"file": ("manual.doc", b"data", "application/msword")},
        data={"title": "Старый формат"},
    )
    assert response.status_code == 400
    assert "PDF, DOCX и TXT" in response.json()["detail"]


def test_upload_to_missing_lab_returns_404(client: TestClient, storage_settings):
    response = client.post(
        "/api/manuals",
        files={"file": ("manual.txt", txt_content(), "text/plain")},
        data={"lab_id": "999"},
    )
    assert response.status_code == 404
    assert list(storage_settings.manuals_dir.iterdir()) == []


def test_attach_and_detach_lab(client: TestClient):
    manual = upload_txt(client).json()
    lab = create_lab(client)

    attached = client.post(f"/api/manuals/{manual['id']}/labs/{lab['id']}")
    assert attached.status_code == 200
    assert [item["id"] for item in attached.json()["labs"]] == [lab["id"]]

    again = client.post(f"/api/manuals/{manual['id']}/labs/{lab['id']}")
    assert len(again.json()["labs"]) == 1

    lab_manuals = client.get(f"/api/labs/{lab['id']}/manuals").json()
    assert lab_manuals["total"] == 1
    assert lab_manuals["items"][0]["id"] == manual["id"]

    detached = client.delete(f"/api/manuals/{manual['id']}/labs/{lab['id']}")
    assert detached.status_code == 200
    assert detached.json()["labs"] == []
    assert client.get(f"/api/labs/{lab['id']}/manuals").json()["total"] == 0


def test_delete_manual_removes_record_and_file(client: TestClient, storage_settings):
    manual = upload_txt(client).json()
    assert len(list(storage_settings.manuals_dir.iterdir())) == 1

    response = client.delete(f"/api/manuals/{manual['id']}")
    assert response.status_code == 204
    assert list(storage_settings.manuals_dir.iterdir()) == []
    assert client.get(f"/api/manuals/{manual['id']}").status_code == 404


def test_search_and_filter_manuals(client: TestClient):
    lab = create_lab(client)
    first = upload_txt(client, title="Первая методичка", lab_id=lab["id"]).json()
    upload_txt(client, title="Вторая методичка")

    searched = client.get("/api/manuals", params={"q": "первая"}).json()
    assert searched["total"] == 1
    assert searched["items"][0]["id"] == first["id"]

    filtered = client.get("/api/manuals", params={"lab_id": lab["id"]}).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == first["id"]
