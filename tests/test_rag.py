from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import ManualChunk
from app.services import rag

TEXT_A = (
    "Дискретность означает конечное число шагов. "
    "Определённость требует однозначности на каждом шаге."
)
TEXT_B = (
    "База данных хранит таблицы и записи. "
    "SQL используется для запросов к данным."
)


def create_lab(client: TestClient, number: int = 1, title: str = "Алгоритмы") -> dict:
    return client.post("/api/labs", json={"number": number, "title": title}).json()


def upload(
    client: TestClient,
    title: str,
    text: str,
    lab_id: int | None = None,
) -> dict:
    data = {"title": title}
    if lab_id is not None:
        data["lab_id"] = str(lab_id)
    response = client.post(
        "/api/manuals",
        files={"file": (f"{title}.txt", text.encode("utf-8"), "text/plain")},
        data=data,
    )
    assert response.status_code == 201
    return response.json()


def build_index(client: TestClient, lab_id: int) -> dict:
    response = client.post(f"/api/labs/{lab_id}/index")
    assert response.status_code == 200
    return response.json()


def test_build_index_and_search(client: TestClient, storage_settings):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])
    upload(client, "Базы данных", TEXT_B, lab["id"])

    info = build_index(client, lab["id"])
    assert info["exists"] is True
    assert info["chunk_count"] == info["actual_chunk_count"] >= 2
    assert info["stale"] is False
    assert info["dim"] == 512

    index_path = storage_settings.indexes_dir / f"lab_{lab['id']}.faiss"
    meta_path = storage_settings.indexes_dir / f"lab_{lab['id']}.json"
    assert index_path.exists()
    assert meta_path.exists()

    response = client.get(
        f"/api/labs/{lab['id']}/search", params={"q": "SQL запросы"}
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert results
    assert results[0]["manual_title"] == "Базы данных"
    assert "SQL" in results[0]["text"]
    assert results[0]["score"] > 0

    limited = client.get(
        f"/api/labs/{lab['id']}/search", params={"q": "SQL", "k": 1}
    ).json()
    assert len(limited["results"]) == 1


def test_index_persists_on_disk(client: TestClient, storage_settings, session):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])
    build_index(client, lab["id"])

    fresh_settings = Settings(
        storage_dir=storage_settings.storage_dir,
        embedding_provider="hashing",
        embedding_dim=512,
    )
    results = rag.search(session, fresh_settings, lab["id"], "дискретность", k=3)

    assert results
    assert "Дискретность" in results[0].text


def test_search_without_index_returns_409(client: TestClient):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])

    response = client.get(f"/api/labs/{lab['id']}/search", params={"q": "алгоритм"})
    assert response.status_code == 409
    assert "не построен" in response.json()["detail"]


def test_build_index_without_chunks(client: TestClient):
    lab = create_lab(client)
    info = build_index(client, lab["id"])

    assert info["exists"] is False
    assert info["chunk_count"] == 0
    assert info["actual_chunk_count"] == 0


def test_upload_to_lab_invalidates_index(client: TestClient):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])
    assert build_index(client, lab["id"])["exists"] is True

    upload(client, "Базы данных", TEXT_B, lab["id"])
    status = client.get(f"/api/labs/{lab['id']}/index").json()

    assert status["exists"] is False
    assert status["actual_chunk_count"] >= 2


def test_attach_manual_invalidates_index(client: TestClient):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])
    build_index(client, lab["id"])

    extra = upload(client, "Базы данных", TEXT_B)
    assert client.get(f"/api/labs/{lab['id']}/index").json()["exists"] is True

    response = client.post(f"/api/manuals/{extra['id']}/labs/{lab['id']}")
    assert response.status_code == 200
    assert client.get(f"/api/labs/{lab['id']}/index").json()["exists"] is False


def test_index_status_detects_stale_chunks(client: TestClient, session):
    lab = create_lab(client)
    manual = upload(client, "Алгоритмы", TEXT_A, lab["id"])
    info = build_index(client, lab["id"])
    assert info["chunk_count"] == 1

    session.add(
        ManualChunk(manual_id=manual["id"], chunk_index=999, text="Новый чанк")
    )
    session.commit()

    status = client.get(f"/api/labs/{lab['id']}/index").json()
    assert status["exists"] is True
    assert status["stale"] is True
    assert status["chunk_count"] == 1
    assert status["actual_chunk_count"] == 2


def test_indexes_are_isolated_per_lab(client: TestClient):
    lab_a = create_lab(client, number=1, title="Лаба A")
    lab_b = create_lab(client, number=2, title="Лаба B")
    upload(client, "Методичка A", TEXT_A, lab_a["id"])
    upload(client, "Методичка B", TEXT_B, lab_b["id"])

    build_index(client, lab_a["id"])
    build_index(client, lab_b["id"])

    results = client.get(
        f"/api/labs/{lab_a['id']}/search", params={"q": "SQL"}
    ).json()["results"]
    assert all(result["manual_title"] != "Методичка B" for result in results)


def test_delete_index(client: TestClient):
    lab = create_lab(client)
    upload(client, "Алгоритмы", TEXT_A, lab["id"])
    build_index(client, lab["id"])

    assert client.delete(f"/api/labs/{lab['id']}/index").status_code == 204
    assert client.get(f"/api/labs/{lab['id']}/index").json()["exists"] is False

    search = client.get(f"/api/labs/{lab['id']}/search", params={"q": "алгоритм"})
    assert search.status_code == 409


def test_delete_manual_invalidates_index(client: TestClient):
    lab = create_lab(client)
    manual = upload(client, "Алгоритмы", TEXT_A, lab["id"])
    build_index(client, lab["id"])

    assert client.delete(f"/api/manuals/{manual['id']}").status_code == 204
    status = client.get(f"/api/labs/{lab['id']}/index").json()

    assert status["exists"] is False
    assert status["actual_chunk_count"] == 0
