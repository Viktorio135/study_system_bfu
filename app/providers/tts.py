from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from app.config import Settings


class TTSError(Exception):
    pass


class TTSProvider(Protocol):
    name: str

    def synthesize(self, text: str) -> bytes: ...


class BrowserTTS:
    name = "browser"

    def synthesize(self, text: str) -> bytes:
        raise TTSError(
            "Браузерный TTS выполняется на клиенте через speechSynthesis"
        )


class PiperTTS:
    name = "piper"

    def __init__(self, binary: str, model_path: str):
        self._binary = binary
        self._model_path = model_path

    def synthesize(self, text: str) -> bytes:
        if not self._model_path:
            raise TTSError("Не задан путь к голосовой модели Piper")

        model_path = Path(self._model_path)
        if not model_path.exists():
            raise TTSError(f"Голосовая модель Piper не найдена: {model_path}")

        binary = shutil.which(self._binary) or (
            self._binary if Path(self._binary).exists() else None
        )
        if binary is None:
            raise TTSError(
                f"Бинарник Piper не найден: {self._binary}. Установите Piper."
            )

        with tempfile.TemporaryDirectory(prefix="assistant_tts_") as tmp:
            target = Path(tmp) / "speech.wav"
            command = [binary, "--model", str(model_path), "--output_file", str(target)]

            try:
                result = subprocess.run(
                    command,
                    input=text.encode("utf-8"),
                    capture_output=True,
                    timeout=60,
                )
            except subprocess.TimeoutExpired as exc:
                raise TTSError("Превышено время синтеза речи") from exc
            except OSError as exc:
                raise TTSError(f"Не удалось запустить Piper: {exc}") from exc

            if result.returncode != 0 or not target.exists():
                detail = result.stderr.decode("utf-8", errors="ignore").strip()[:300]
                message = "Piper не смог синтезировать речь"
                if detail:
                    message = f"{message}: {detail}"
                raise TTSError(message)

            data = target.read_bytes()

        if not data:
            raise TTSError("Piper вернул пустой аудиофайл")
        return data


def create_tts_provider(settings: Settings) -> TTSProvider:
    provider = settings.tts_provider.strip().lower()

    if provider == "browser":
        return BrowserTTS()
    if provider == "piper":
        return PiperTTS(settings.piper_binary, settings.piper_model_path)

    raise TTSError(f"Неизвестный провайдер TTS: {settings.tts_provider}")
