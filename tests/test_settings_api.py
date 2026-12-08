from __future__ import annotations

import io
import wave

from fastapi.testclient import TestClient

from app.services.app_settings import overrides_path


def make_wav(seconds: float = 0.2, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def test_read_settings(client: TestClient, storage_settings):
    response = client.get("/api/settings")
    assert response.status_code == 200

    body = response.json()
    values = body["settings"]
    assert values["asr_provider"] == "mock"
    assert values["llm_provider"] == "mock"
    assert values["embedding_provider"] == "hashing"
    assert "llm_api_key" not in values

    read_only = body["read_only"]
    assert read_only["version"] == "0.1.0"
    assert read_only["storage_dir"] == str(storage_settings.storage_dir)
    assert read_only["llm_api_key_configured"] == bool(
        storage_settings.llm_api_key
    )
    assert "llm_api_key" not in read_only
    assert read_only["overrides_file"] == str(
        overrides_path(storage_settings)
    )


def test_update_applies_at_runtime(client: TestClient, storage_settings):
    response = client.put(
        "/api/settings",
        json={"asr_mock_text": "новая тестовая фраза"},
    )
    assert response.status_code == 200
    assert response.json()["settings"]["asr_mock_text"] == "новая тестовая фраза"

    assert overrides_path(storage_settings).exists()

    transcribed = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert transcribed.status_code == 200
    assert transcribed.json()["text"] == "новая тестовая фраза"

    switched = client.put(
        "/api/settings",
        json={"asr_provider": "faster_whisper"},
    )
    assert switched.status_code == 200

    info = client.get("/api/asr/info").json()
    assert info["provider"] == "faster_whisper"

    client.post("/api/settings/reset")
    assert client.get("/api/asr/info").json()["provider"] == "mock"


def test_settings_validation(client: TestClient):
    bad_provider = client.put(
        "/api/settings",
        json={"asr_provider": "nope"},
    )
    assert bad_provider.status_code == 422

    bad_dim = client.put(
        "/api/settings",
        json={"embedding_dim": 10},
    )
    assert bad_dim.status_code == 422

    unknown = client.put("/api/settings", json={"unknown_field": 1})
    assert unknown.status_code == 422


def test_reset_settings(client: TestClient, storage_settings):
    client.put("/api/settings", json={"asr_mock_text": "временный текст"})

    response = client.post("/api/settings/reset")
    assert response.status_code == 200
    assert response.json()["settings"]["asr_mock_text"] == (
        storage_settings.asr_mock_text
    )
    assert not overrides_path(storage_settings).exists()


def test_settings_status(client: TestClient, storage_settings):
    response = client.get("/api/settings/status")
    assert response.status_code == 200

    body = response.json()
    components = {item["name"]: item for item in body["components"]}
    assert components["ASR"]["available"] is True
    assert components["LLM"]["available"] is True
    assert components["embeddings"]["available"] is True
    assert components["TTS"]["available"] is True
    assert components["database"]["available"] is True

    assert body["versions"]["app"] == "0.1.0"
    assert body["models"]["asr"] == storage_settings.asr_model
    assert body["ollama_bootstrap"]["status"] == "disabled"
