from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.config import Settings


class ASRError(Exception):
    pass


def _patch_pyav_compat() -> None:
    """faster-whisper 1.2.1 передаёт metadata_errors, удалённый в PyAV 19."""
    try:
        import av
    except ImportError:
        return

    try:
        major = int(str(getattr(av, "__version__", "0")).split(".", 1)[0])
    except ValueError:
        return
    if major < 19:
        return

    original_open = av.open
    if getattr(original_open, "_assistant_metadata_errors_compat", False):
        return

    def _open(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return original_open(*args, **kwargs)

    _open._assistant_metadata_errors_compat = True
    av.open = _open


class ASRProvider(Protocol):
    name: str
    model: str

    def transcribe(self, audio_path: Path) -> str: ...


class MockASR:
    name = "mock"
    model = "mock-asr"

    def __init__(self, text: str):
        self._text = text

    def transcribe(self, audio_path: Path) -> str:
        if not audio_path.exists():
            raise ASRError("Аудиофайл не найден")
        return self._text


class FasterWhisperASR:
    name = "faster_whisper"

    def __init__(
        self,
        model_name: str,
        device: str = "cpu",
        compute_type: str = "int8",
        language: str = "ru",
    ):
        self.model = model_name
        self._device = device
        self._compute_type = compute_type
        self._language = language
        self._loaded = None

    def _ensure_model(self) -> None:
        if self._loaded is not None:
            return

        _patch_pyav_compat()

        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ASRError(
                "faster-whisper не установлен. Установите зависимости проекта."
            ) from exc

        try:
            self._loaded = WhisperModel(
                self.model,
                device=self._device,
                compute_type=self._compute_type,
            )
        except Exception as exc:
            message = str(exc)
            hint = ""
            if "CERTIFICATE_VERIFY_FAILED" in message or "certificate verify failed" in message:
                hint = (
                    " Проверьте сертификаты: для python.org выполните "
                    "Install Certificates.command или задайте SSL_CERT_FILE/"
                    "REQUESTS_CA_BUNDLE на файл certifi."
                )
            raise ASRError(
                f"Не удалось загрузить ASR-модель {self.model}: {message}{hint}"
            ) from exc

    def transcribe(self, audio_path: Path) -> str:
        self._ensure_model()

        try:
            segments, _ = self._loaded.transcribe(
                str(audio_path),
                language=self._language,
                vad_filter=True,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as exc:
            raise ASRError(f"Ошибка распознавания речи: {exc}") from exc

        if not text:
            raise ASRError("Речь не распознана. Попробуйте записать ответ ещё раз.")
        return text


@lru_cache(maxsize=4)
def _cached_asr_provider(
    provider: str,
    model: str,
    device: str,
    compute_type: str,
    language: str,
    mock_text: str,
) -> ASRProvider:
    if provider == "mock":
        return MockASR(mock_text)
    if provider in {"faster_whisper", "faster-whisper", "whisper"}:
        return FasterWhisperASR(
            model,
            device=device,
            compute_type=compute_type,
            language=language,
        )
    raise ASRError(f"Неизвестный провайдер ASR: {provider}")


def create_asr_provider(settings: Settings) -> ASRProvider:
    provider = settings.asr_provider.strip().lower()
    if provider == "mock":
        return _cached_asr_provider("mock", "", "", "", "", settings.asr_mock_text)
    if provider in {"faster_whisper", "faster-whisper", "whisper"}:
        return _cached_asr_provider(
            provider,
            settings.asr_model,
            settings.asr_device,
            settings.asr_compute_type,
            settings.asr_language,
            "",
        )
    raise ASRError(f"Неизвестный провайдер ASR: {settings.asr_provider}")
