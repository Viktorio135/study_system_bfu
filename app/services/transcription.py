from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.providers.asr import create_asr_provider
from app.services.audio import convert_to_wav


@dataclass(frozen=True)
class Transcription:
    text: str
    provider: str
    model: str
    wav_bytes: bytes = b""


def transcribe_bytes(content: bytes, suffix: str, settings: Settings) -> Transcription:
    wav_bytes = convert_to_wav(content, suffix, settings.ffmpeg_binary)
    provider = create_asr_provider(settings)

    with tempfile.TemporaryDirectory(prefix="assistant_asr_") as tmp:
        audio_path = Path(tmp) / "audio.wav"
        audio_path.write_bytes(wav_bytes)
        text = provider.transcribe(audio_path)

    return Transcription(
        text=text,
        provider=provider.name,
        model=provider.model,
        wav_bytes=wav_bytes,
    )
