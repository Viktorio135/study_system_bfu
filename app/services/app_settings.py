from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.config import Settings

logger = logging.getLogger(__name__)

MUTABLE_FIELDS = {
    "asr_provider",
    "asr_model",
    "asr_device",
    "asr_compute_type",
    "asr_language",
    "asr_mock_text",
    "llm_provider",
    "llm_model",
    "llm_base_url",
    "llm_timeout",
    "llm_temperature",
    "llm_max_retries",
    "llm_auto_pull",
    "llm_auto_start",
    "llm_auto_install",
    "allow_external_llm",
    "prompt_version",
    "embedding_provider",
    "embedding_model",
    "embedding_dim",
    "tts_provider",
    "piper_binary",
    "piper_model_path",
    "ffmpeg_binary",
    "ssl_cert_file",
}


class SettingsError(Exception):
    pass


def overrides_path(base: Settings) -> Path:
    return base.storage_dir / "settings.json"


def read_overrides(base: Settings) -> dict[str, Any]:
    path = overrides_path(base)
    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("Не удалось прочитать %s", path)
        return {}

    if not isinstance(data, dict):
        return {}
    return {
        key: value
        for key, value in data.items()
        if key in MUTABLE_FIELDS
    }


def _build(base: Settings, overrides: dict[str, Any]) -> Settings:
    values = base.model_dump()
    values.update(overrides)
    return Settings(**values)


def effective_settings(base: Settings) -> Settings:
    overrides = read_overrides(base)
    if not overrides:
        return base

    try:
        return _build(base, overrides)
    except ValidationError:
        logger.exception("Некорректные переопределения настроек, использую базовые")
        return base


def save_settings(base: Settings, updates: dict[str, Any]) -> Settings:
    unknown = set(updates) - MUTABLE_FIELDS
    if unknown:
        raise SettingsError(
            "Неизвестные параметры: " + ", ".join(sorted(unknown))
        )

    current = read_overrides(base)
    for key, value in updates.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value

    try:
        merged = _build(base, current)
    except ValidationError as exc:
        raise SettingsError(str(exc)) from exc

    path = overrides_path(base)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(current, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return merged


def reset_settings(base: Settings) -> Settings:
    overrides_path(base).unlink(missing_ok=True)
    return base
