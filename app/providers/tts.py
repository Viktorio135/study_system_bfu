from __future__ import annotations

import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.config import Settings
from app.services.audio import AudioProcessingError, convert_to_wav

_SUFFIXES = {
    "darwin": ".aiff",
    "linux": ".wav",
    "windows": ".wav",
}


class TTSError(Exception):
    pass


def tts_available(settings: Settings) -> bool:
    system = platform.system().lower()
    if system == "darwin":
        return shutil.which("say") is not None
    if system == "linux":
        return (
            shutil.which("espeak-ng") is not None
            or shutil.which("espeak") is not None
        )
    if system == "windows":
        return shutil.which("powershell") is not None or shutil.which("pwsh") is not None
    return False


def synthesize_speech(text: str, settings: Settings) -> bytes:
    text = (text or "").strip()
    if not text:
        raise TTSError("Нет текста для озвучивания")

    system = platform.system().lower()
    with tempfile.TemporaryDirectory(prefix="assistant_tts_") as tmp:
        folder = Path(tmp)
        raw = folder / f"speech{_SUFFIXES.get(system, '.wav')}"

        if system == "darwin":
            command = ["say", "-o", str(raw), text]
        elif system == "linux":
            binary = shutil.which("espeak-ng") or shutil.which("espeak")
            if binary is None:
                raise TTSError("espeak/espeak-ng не найден")
            command = [
                binary,
                "-v",
                settings.tts_language or "ru",
                "-w",
                str(raw),
                text,
            ]
        elif system == "windows":
            binary = shutil.which("powershell") or shutil.which("pwsh")
            if binary is None:
                raise TTSError("PowerShell не найден")
            safe_text = text.replace("'", "''")
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.SetOutputToWaveFile('{str(raw).replace(chr(92), chr(92) * 2)}'); "
                f"$s.Speak('{safe_text}'); $s.Dispose()"
            )
            command = [binary, "-NoProfile", "-Command", script]
        else:
            raise TTSError(f"Серверный TTS не поддержан на {system}")

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                timeout=120,
            )
        except FileNotFoundError as exc:
            raise TTSError("Системный синтезатор речи не найден") from exc
        except subprocess.TimeoutExpired as exc:
            raise TTSError("Превышено время синтеза речи") from exc

        if result.returncode != 0 or not raw.exists() or raw.stat().st_size == 0:
            detail = result.stderr.decode("utf-8", errors="ignore").strip()[:300]
            message = "Не удалось синтезировать речь"
            if detail:
                message = f"{message}: {detail}"
            raise TTSError(message)

        content = raw.read_bytes()
        suffix = raw.suffix.lower()

    if suffix == ".wav":
        wav = content
    else:
        try:
            wav = convert_to_wav(content, suffix, settings.ffmpeg_binary)
        except AudioProcessingError as exc:
            raise TTSError(str(exc)) from exc

    if not wav:
        raise TTSError("Синтез речи вернул пустой файл")
    return wav
