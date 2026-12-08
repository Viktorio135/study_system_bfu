from __future__ import annotations

from pathlib import Path

from app.config import Settings


class PromptError(Exception):
    pass


def load_prompt(settings: Settings, name: str) -> str:
    path = (
        settings.base_dir
        / "prompts"
        / settings.prompt_version
        / f"{name}.md"
    )
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PromptError(
            f"Не найден промпт {name} версии {settings.prompt_version}"
        ) from exc
