from __future__ import annotations

import logging
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Answer, Attempt
from app.services.audio import AudioProcessingError, convert_to_wav, ffmpeg_path

logger = logging.getLogger(__name__)

ALLOWED_SUFFIXES = {
    ".webm",
    ".wav",
    ".ogg",
    ".oga",
    ".mp3",
    ".m4a",
    ".mp4",
    ".aac",
    ".flac",
}


@dataclass(frozen=True)
class AnswerAudio:
    content: bytes
    suffix: str = ".webm"
    wav_bytes: bytes = b""


def _relative(path: Path, settings: Settings) -> str:
    try:
        return str(path.relative_to(settings.base_dir))
    except ValueError:
        return str(path)


def resolve_audio_path(path: str | None, settings: Settings) -> Path | None:
    if not path:
        return None
    candidate = Path(path)
    return candidate if candidate.is_absolute() else settings.base_dir / candidate


def attempt_audio_dir(settings: Settings, attempt_id: int) -> Path:
    return settings.audio_dir / f"attempt_{attempt_id}"


def _attempt_started_at(attempt: Attempt) -> datetime:
    started = attempt.datetime_start
    if started.tzinfo is None:
        return started.replace(tzinfo=UTC)
    return started.astimezone(UTC)


def _is_stale(path: Path, attempt: Attempt) -> bool:
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return False
    return (modified - _attempt_started_at(attempt)).total_seconds() < -1.0


def _attempt_started_timestamp(attempt: Attempt) -> float:
    return _attempt_started_at(attempt).timestamp() - 1.0


def save_attempt_start_audio(
    settings: Settings,
    attempt_id: int,
    audio: AnswerAudio,
) -> str:
    suffix = audio.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        suffix = ".webm"

    folder = attempt_audio_dir(settings, attempt_id)
    folder.mkdir(parents=True, exist_ok=True)

    original = folder / f"intro{suffix}"
    original.write_bytes(audio.content)

    wav_target = folder / "intro.wav"
    if audio.wav_bytes:
        wav_target.write_bytes(audio.wav_bytes)
    elif suffix == ".wav":
        wav_target.write_bytes(audio.content)
    else:
        try:
            wav_target.write_bytes(
                convert_to_wav(audio.content, suffix, settings.ffmpeg_binary)
            )
        except AudioProcessingError:
            logger.warning("Не удалось сохранить WAV вступления попытки %s", attempt_id)

    return _relative(original, settings)


def attempt_stem_path(settings: Settings, attempt_id: int, cluster: str) -> Path:
    safe_cluster = re.sub(r"[^0-9A-Za-z_-]", "", cluster)[:50] or "assistant"
    return attempt_audio_dir(settings, attempt_id) / f"assistant_{safe_cluster}.wav"


def save_attempt_stem_audio(
    settings: Settings,
    attempt_id: int,
    cluster: str,
    wav_bytes: bytes,
) -> Path:
    folder = attempt_audio_dir(settings, attempt_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = attempt_stem_path(settings, attempt_id, cluster)
    target.write_bytes(wav_bytes)
    return target


def save_answer_audio(
    settings: Settings,
    attempt_id: int,
    answer_id: int,
    audio: AnswerAudio,
) -> str:
    suffix = audio.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        suffix = ".webm"

    folder = attempt_audio_dir(settings, attempt_id)
    folder.mkdir(parents=True, exist_ok=True)

    original = folder / f"answer_{answer_id}{suffix}"
    original.write_bytes(audio.content)

    wav_target = folder / f"answer_{answer_id}.wav"
    if audio.wav_bytes:
        wav_target.write_bytes(audio.wav_bytes)
    elif suffix == ".wav":
        wav_target.write_bytes(audio.content)
    else:
        try:
            wav_target.write_bytes(
                convert_to_wav(audio.content, suffix, settings.ffmpeg_binary)
            )
        except AudioProcessingError:
            logger.warning("Не удалось сохранить WAV для ответа %s", answer_id)

    return _relative(original, settings)


def _answer_wav_path(settings: Settings, answer: Answer) -> Path | None:
    original = resolve_audio_path(answer.audio_path, settings)
    if original is None:
        return None
    wav_path = original.with_suffix(".wav")
    return wav_path if wav_path.exists() else None


def _attempt_clip_paths(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> list[Path]:
    answers = list(
        session.scalars(
            select(Answer)
            .where(Answer.attempt_id == attempt.id)
            .order_by(Answer.id)
        )
    )
    clips: list[Path] = []
    started_at = _attempt_started_timestamp(attempt)

    folder = attempt_audio_dir(settings, attempt.id)
    intro = folder / "intro.wav"
    if intro.exists():
        try:
            if intro.stat().st_mtime >= started_at:
                clips.append(intro)
        except OSError:
            pass

    for answer in answers:
        clip = _answer_wav_path(settings, answer)

        stem = folder / f"assistant_{answer.id}.wav"
        if stem.exists():
            try:
                if stem.stat().st_mtime >= started_at:
                    clips.append(stem)
            except OSError:
                pass

        if clip is not None:
            clips.append(clip)

    return clips


def _concat_wavs(paths: list[Path], target: Path) -> None:
    with wave.open(str(target), "wb") as output:
        params = None
        for path in paths:
            with wave.open(str(path), "rb") as source:
                current = source.getparams()
                signature = (
                    current.nchannels,
                    current.sampwidth,
                    current.framerate,
                )
                if params is None:
                    output.setparams(current)
                    params = signature
                elif signature != params:
                    raise AudioProcessingError(
                        "Несовместимые параметры WAV при сборке записи"
                    )
                output.writeframes(source.readframes(source.getnframes()))


def _concat_with_ffmpeg(
    paths: list[Path],
    target: Path,
    settings: Settings,
) -> bool:
    binary = ffmpeg_path(settings.ffmpeg_binary)
    if binary is None:
        return False

    list_file = target.parent / "concat.txt"
    list_file.write_text(
        "\n".join(f"file '{path.as_posix()}'" for path in paths),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            binary,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-ac",
            "1",
            "-ar",
            "16000",
            str(target),
        ],
        capture_output=True,
        timeout=120,
    )
    list_file.unlink(missing_ok=True)
    return result.returncode == 0 and target.exists()


def _encode_webm(wav_path: Path, target: Path, settings: Settings) -> bool:
    binary = ffmpeg_path(settings.ffmpeg_binary)
    if binary is None:
        return False

    result = subprocess.run(
        [
            binary,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(wav_path),
            "-c:a",
            "libopus",
            "-b:a",
            "48k",
            str(target),
        ],
        capture_output=True,
        timeout=120,
    )
    return result.returncode == 0 and target.exists()


def combine_attempt_audio(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> None:
    folder = attempt_audio_dir(settings, attempt.id)
    full_wav = folder / "full.wav"
    full_webm = folder / "full.webm"

    if full_wav.exists() and _is_stale(full_wav, attempt):
        full_wav.unlink(missing_ok=True)
        full_webm.unlink(missing_ok=True)
    elif full_webm.exists() and _is_stale(full_webm, attempt):
        full_webm.unlink(missing_ok=True)

    started_at = _attempt_started_timestamp(attempt)
    for candidate in folder.glob("assistant_*.wav"):
        try:
            if candidate.stat().st_mtime < started_at:
                candidate.unlink(missing_ok=True)
        except OSError:
            pass

    intro = folder / "intro.wav"
    if intro.exists():
        try:
            if intro.stat().st_mtime < started_at:
                intro.unlink(missing_ok=True)
        except OSError:
            pass

    wav_paths = _attempt_clip_paths(session, settings, attempt)

    if not wav_paths:
        if full_wav.exists():
            if not full_webm.exists():
                _encode_webm(full_wav, full_webm, settings)
            attempt.audio_wav_path = _relative(full_wav, settings)
            attempt.audio_path = (
                _relative(full_webm, settings) if full_webm.exists() else None
            )
        else:
            attempt.audio_wav_path = None
            attempt.audio_path = None
        return

    if not full_wav.exists():
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if len(wav_paths) == 1:
                shutil.copyfile(wav_paths[0], full_wav)
            else:
                _concat_wavs(wav_paths, full_wav)
        except (AudioProcessingError, wave.Error, OSError):
            logger.warning("Не удалось собрать WAV, пробую ffmpeg")
            if not _concat_with_ffmpeg(wav_paths, full_wav, settings):
                logger.warning("Сборка аудио попытки %s не удалась", attempt.id)
                return

    if not full_webm.exists():
        _encode_webm(full_wav, full_webm, settings)

    attempt.audio_wav_path = _relative(full_wav, settings)
    if full_webm.exists():
        attempt.audio_path = _relative(full_webm, settings)
    elif not attempt.audio_path:
        attempt.audio_path = None


def ensure_attempt_audio(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> bool:
    combine_attempt_audio(session, settings, attempt)
    path = resolve_audio_path(attempt.audio_wav_path, settings)
    return bool(path and path.exists())
