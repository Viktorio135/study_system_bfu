from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.e2e

if os.environ.get("RUN_E2E") != "1":
    pytest.skip(
        "E2E выключены. Запуск: RUN_E2E=1 pytest -m e2e",
        allow_module_level=True,
    )

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]

MANUAL_TEXT = (
    "Алгоритм — это точное предписание исполнителю о последовательности действий. "
    "Дискретность означает конечное число шагов."
)
QUESTION = "Что такое алгоритм?"
REFERENCE = "Алгоритм — это точное предписание исполнителю."


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(base_url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(base_url + "/health", timeout=0.5).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("Сервер не поднялся")


def _seed(base_url: str) -> None:
    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        student = client.post(
            "/api/students",
            json={
                "last_name": "Иванов",
                "first_name": "Иван",
                "middle_name": "Иванович",
                "group_name": "ИУ7-11Б",
            },
        )
        assert student.status_code == 201, student.text

        lab = client.post(
            "/api/labs",
            json={
                "number": 1,
                "title": "Алгоритмы",
                "main_questions_count": 1,
            },
        )
        assert lab.status_code == 201, lab.text
        lab_id = lab.json()["id"]

        manual = client.post(
            "/api/manuals",
            files={
                "file": (
                    "manual.txt",
                    MANUAL_TEXT.encode("utf-8"),
                    "text/plain",
                )
            },
            data={"title": "Методичка", "lab_id": str(lab_id)},
        )
        assert manual.status_code == 201, manual.text

        question = client.post(
            f"/api/labs/{lab_id}/questions",
            json={"text": QUESTION, "reference_answer": REFERENCE},
        )
        assert question.status_code == 201, question.text


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    storage = tmp_path_factory.mktemp("e2e_storage")
    (storage / "db").mkdir(parents=True, exist_ok=True)
    db_path = storage / "db" / "app.db"

    from app.db import models  # noqa: F401
    from app.db.base import Base, create_db_engine

    engine = create_db_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    engine.dispose()

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env.update(
        {
            "ASSISTANT_STORAGE_DIR": str(storage),
            "ASSISTANT_DB_URL": f"sqlite:///{db_path}",
            "ASSISTANT_ASR_PROVIDER": "mock",
            "ASSISTANT_ASR_MOCK_TEXT": (
                "Иванов Иван Иванович, группа ИУ7-11Б, "
                "лабораторная работа номер 1"
            ),
            "ASSISTANT_LLM_PROVIDER": "mock",
            "ASSISTANT_EMBEDDING_PROVIDER": "hashing",
            "ASSISTANT_OPEN_BROWSER": "false",
            "ASSISTANT_LOG_LEVEL": "WARNING",
        }
    )

    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        _wait_for_server(base_url)
        _seed(base_url)
        yield base_url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.fixture(scope="module")
def browser_page(server):
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(
                args=[
                    "--use-fake-device-for-media-stream",
                    "--use-fake-ui-for-media-stream",
                ]
            )
        except Exception as exc:
            pytest.skip(f"Не установлен Chromium для Playwright: {exc}")

        context = browser.new_context(permissions=["microphone"])
        page = context.new_page()
        try:
            yield page
        finally:
            context.close()
            browser.close()


def test_student_full_flow(browser_page, server):
    page = browser_page
    page.goto(server + "/student")

    page.check("#consent")
    page.click("#start-button")
    page.locator("#screen-record").wait_for(state="visible")

    page.wait_for_timeout(1200)
    page.click("#record-toggle")

    page.locator("#screen-result").wait_for(state="visible", timeout=30_000)
    assert "Иванов" in page.locator("#student-value").inner_text()

    page.click("#confirm-button")
    page.locator("#screen-defense").wait_for(state="visible", timeout=15_000)

    page.click("#answer-manual-toggle")
    page.fill("#answer-manual-text", REFERENCE)
    page.click("#answer-manual-submit")

    page.locator("#screen-final").wait_for(state="visible", timeout=20_000)
    assert "5" in page.locator("#final-grade").inner_text()
