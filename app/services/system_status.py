from __future__ import annotations

import importlib.metadata
import importlib.util
import platform
from pathlib import Path

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings
from app.providers.llm import normalize_ollama_base_url
from app.services.audio import ffmpeg_path


def _package_version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _module_installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _ffmpeg_status(settings: Settings) -> dict:
    path = ffmpeg_path(settings.ffmpeg_binary)
    return {
        "name": "ffmpeg",
        "available": path is not None,
        "detail": path or "не найден; задайте ASSISTANT_FFMPEG_BINARY",
    }


def _asr_status(settings: Settings) -> dict:
    provider = settings.asr_provider.strip().lower()

    if provider == "mock":
        return {
            "name": "ASR",
            "available": True,
            "detail": "mock — фиксированный текст, модель не требуется",
        }

    installed = _module_installed("faster_whisper")
    if not installed:
        return {
            "name": "ASR",
            "available": False,
            "detail": "faster-whisper не установлен",
        }

    model = settings.asr_model
    cached = False
    if "/" not in model:
        cache = (
            Path.home()
            / ".cache"
            / "huggingface"
            / "hub"
            / f"models--Systran--faster-whisper-{model}"
            / "snapshots"
        )
        cached = cache.is_dir()

    detail = f"faster-whisper · модель {model}"
    detail += " · в кэше" if cached else " · будет скачана при первом запуске"
    return {"name": "ASR", "available": True, "detail": detail}


def _llm_status(settings: Settings) -> dict:
    provider = settings.llm_provider.strip().lower()

    if provider == "mock":
        return {
            "name": "LLM",
            "available": True,
            "detail": "mock — детерминированные ответы",
        }

    if provider == "ollama":
        base_url = normalize_ollama_base_url(settings.llm_base_url)
        url = base_url + "/api/tags"
        try:
            response = httpx.get(url, timeout=2.0)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            message = str(exc).strip()
            detail = f"Ollama недоступна ({url}): {type(exc).__name__}"
            if message:
                detail += f" — {message[:200]}"
            return {
                "name": "LLM",
                "available": False,
                "detail": detail,
            }

        names = [
            item.get("name", "")
            for item in data.get("models", [])
            if isinstance(item, dict)
        ]
        if settings.llm_model not in names:
            return {
                "name": "LLM",
                "available": False,
                "detail": (
                    "Ollama доступна, но модель "
                    f"{settings.llm_model} не найдена (ollama pull …)"
                ),
            }
        return {
            "name": "LLM",
            "available": True,
            "detail": f"Ollama · {settings.llm_model}",
        }

    return {
        "name": "LLM",
        "available": False,
        "detail": "неизвестный провайдер LLM; используйте mock или ollama",
    }


def _embedding_status(settings: Settings) -> dict:
    return {
        "name": "embeddings",
        "available": True,
        "detail": f"hashing · dim {settings.embedding_dim}",
    }


def _tts_status(settings: Settings) -> dict:
    from app.providers.tts import tts_available

    detail = (
        "системный TTS + браузерный fallback"
        if tts_available(settings)
        else "браузерный speechSynthesis"
    )
    return {
        "name": "TTS",
        "available": True,
        "detail": detail,
    }


def _database_status(session: Session, settings: Settings) -> dict:
    try:
        session.execute(text("SELECT 1"))
        available = True
        detail = str(settings.db_path)
    except Exception as exc:
        available = False
        detail = f"ошибка: {type(exc).__name__}"
    return {"name": "database", "available": available, "detail": detail}


def collect_status(session: Session, settings: Settings) -> dict:
    components = [
        _ffmpeg_status(settings),
        _asr_status(settings),
        _llm_status(settings),
        _embedding_status(settings),
        _tts_status(settings),
        _database_status(session, settings),
    ]

    versions = {
        "app": settings.version,
        "python": platform.python_version(),
        "faster-whisper": _package_version("faster-whisper"),
        "faiss-cpu": _package_version("faiss-cpu"),
        "reportlab": _package_version("reportlab"),
        "rapidfuzz": _package_version("rapidfuzz"),
    }

    models = {
        "asr": settings.asr_model,
        "llm": settings.llm_model,
        "embedding": f"hashing-{settings.embedding_dim}",
        "prompt": settings.prompt_version,
    }

    return {"components": components, "versions": versions, "models": models}
