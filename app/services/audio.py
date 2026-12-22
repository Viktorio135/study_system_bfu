from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

TARGET_SAMPLE_RATE = 16_000
MAX_AUDIO_SIZE = 25 * 1024 * 1024
SUPPORTED_AUDIO_SUFFIXES = {
    ".webm",
    ".wav",
    ".ogg",
    ".oga",
    ".mp3",
    ".m4a",
    ".mp4",
    ".aac",
    ".flac",
    ".aif",
    ".aiff",
}


class AudioProcessingError(Exception):
    pass


def ffmpeg_path(binary: str = "ffmpeg") -> str | None:
    candidate = Path(binary)
    if candidate.is_absolute() or "/" in binary or "\\" in binary:
        return str(candidate) if candidate.exists() else None

    found = shutil.which(binary)
    if found:
        return found

    try:
        import imageio_ffmpeg
    except ImportError:
        return None

    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def convert_to_wav(
    content: bytes,
    suffix: str,
    ffmpeg_binary: str = "ffmpeg",
) -> bytes:
    if not content:
        raise AudioProcessingError("Аудиофайл пуст")
    if len(content) > MAX_AUDIO_SIZE:
        raise AudioProcessingError("Аудиофайл больше 25 МБ")

    suffix = suffix.lower()
    if suffix not in SUPPORTED_AUDIO_SUFFIXES:
        raise AudioProcessingError(
            "Неподдерживаемый формат аудио. Используйте WebM, WAV, OGG, MP3 или M4A."
        )

    binary = ffmpeg_path(ffmpeg_binary)
    if binary is None:
        if suffix == ".wav":
            return content
        raise AudioProcessingError(
            "ffmpeg не найден. Установите ffmpeg, пакет imageio-ffmpeg "
            "или задайте ASSISTANT_FFMPEG_BINARY."
        )

    with tempfile.TemporaryDirectory(prefix="assistant_audio_") as tmp:
        source = Path(tmp) / f"input{suffix}"
        target = Path(tmp) / "output.wav"
        source.write_bytes(content)

        command = [
            binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-f",
            "wav",
            str(target),
        ]

        try:
            result = subprocess.run(command, capture_output=True, timeout=60)
        except FileNotFoundError as exc:
            raise AudioProcessingError(
                "ffmpeg не найден. Установите ffmpeg и повторите."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AudioProcessingError("Превышено время конвертации аудио") from exc

        if result.returncode != 0 or not target.exists():
            detail = result.stderr.decode("utf-8", errors="ignore").strip()[:300]
            message = "Не удалось конвертировать аудио"
            if detail:
                message = f"{message}: {detail}"
            raise AudioProcessingError(message)

        data = target.read_bytes()

    if not data:
        raise AudioProcessingError("Не удалось получить WAV после конвертации")
    return data
