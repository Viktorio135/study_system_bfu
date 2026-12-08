from __future__ import annotations

import io
import subprocess
import tempfile
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.providers.asr import ASRError, create_asr_provider
from app.providers.tts import PiperTTS, TTSError
from app.services import audio as audio_service


def make_wav(seconds: float = 0.3, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def test_transcribe_wav_with_mock_provider(client: TestClient):
    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["provider"] == "mock"
    assert body["model"] == "mock-asr"
    assert "Иванов" in body["text"]


def test_asr_info_reports_mock(client: TestClient):
    info = client.get("/api/asr/info").json()
    assert info == {"provider": "mock", "model": "mock-asr"}


def test_transcribe_empty_file(client: TestClient):
    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.wav", b"", "audio/wav")},
    )
    assert response.status_code == 400
    assert "пуст" in response.json()["detail"]


def test_transcribe_rejects_unsupported_format(client: TestClient):
    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.txt", b"data", "text/plain")},
    )
    assert response.status_code == 400
    assert "формат" in response.json()["detail"]


def test_webm_without_ffmpeg_returns_clear_error(client: TestClient, monkeypatch):
    monkeypatch.setattr(
        audio_service, "ffmpeg_path", lambda binary="ffmpeg": None
    )

    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.webm", b"\x1aE\xdf\xa3data", "audio/webm")},
    )
    assert response.status_code == 400
    assert "ffmpeg" in response.json()["detail"]


def test_wav_passthrough_without_ffmpeg(client: TestClient, monkeypatch):
    monkeypatch.setattr(
        audio_service, "ffmpeg_path", lambda binary="ffmpeg": None
    )

    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.json()["provider"] == "mock"


def test_transcribe_webm_when_ffmpeg_available(client: TestClient):
    ffmpeg = audio_service.ffmpeg_path()
    if not ffmpeg:
        pytest.skip("ffmpeg недоступен")

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "answer.wav"
        target = Path(tmp) / "answer.webm"
        source.write_bytes(make_wav())

        result = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(source),
                "-c:a",
                "libopus",
                str(target),
            ],
            capture_output=True,
        )
        if result.returncode != 0 or not target.exists():
            pytest.skip("ffmpeg без кодека libopus")

        content = target.read_bytes()

    response = client.post(
        "/api/asr/transcribe",
        files={"file": ("answer.webm", content, "audio/webm")},
    )
    assert response.status_code == 200
    assert response.json()["provider"] == "mock"


def test_mock_asr_uses_configured_text(tmp_path):
    provider = create_asr_provider(
        Settings(
            asr_provider="mock",
            asr_mock_text="тестовая фраза для распознавания",
        )
    )
    audio_path = tmp_path / "answer.wav"
    audio_path.write_bytes(make_wav())

    assert provider.transcribe(audio_path) == "тестовая фраза для распознавания"


def test_pyav_metadata_errors_compat(tmp_path):
    av = pytest.importorskip("av")
    from app.providers.asr import _patch_pyav_compat

    try:
        major = int(str(av.__version__).split(".", 1)[0])
    except ValueError:
        pytest.skip("не удалось определить версию PyAV")
    if major < 19:
        pytest.skip("PyAV поддерживает metadata_errors нативно")

    _patch_pyav_compat()

    wav_path = tmp_path / "answer.wav"
    wav_path.write_bytes(make_wav())

    with av.open(str(wav_path), mode="r", metadata_errors="ignore") as container:
        assert container is not None


def test_unknown_asr_provider():
    with pytest.raises(ASRError):
        create_asr_provider(Settings(asr_provider="unknown"))


def test_tts_defaults_to_browser(client: TestClient):
    info = client.get("/api/tts/info").json()
    assert info == {"provider": "browser", "server_synthesis": False}

    response = client.post("/api/tts/synthesize", json={"text": "Привет"})
    assert response.status_code == 409
    assert "браузерный" in response.json()["detail"].lower()


def test_tts_empty_text_validation(client: TestClient):
    response = client.post("/api/tts/synthesize", json={"text": "   "})
    assert response.status_code == 422


def test_piper_requires_model_path():
    with pytest.raises(TTSError):
        PiperTTS("piper", "").synthesize("текст")
