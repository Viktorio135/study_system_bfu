from __future__ import annotations

import sys

from app.config import get_settings
from app.services.app_settings import effective_settings
from app.services.ollama_bootstrap import ensure_model

STATUS_LABELS = {
    "checking": "проверка Ollama",
    "starting": "запуск Ollama",
    "installing": "установка Ollama",
    "pulling": "скачивание модели",
    "ready": "готово",
    "error": "ошибка",
    "idle": "ожидание",
    "disabled": "выключено",
}


def main() -> int:
    settings = effective_settings(get_settings())

    if settings.llm_provider.strip().lower() != "ollama":
        print("LLM-провайдер не Ollama — модель не требуется.")
        return 0

    if not settings.llm_auto_pull and not settings.llm_auto_start:
        print("Автоподготовка Ollama отключена в настройках.")
        return 0
    print(f"Проверяю модель Ollama: {settings.llm_model}")

    state = {"last_status": None, "last_percent": -1}

    def progress(current: dict) -> None:
        status = current.get("status", "")
        total = int(current.get("total") or 0)
        downloaded = int(current.get("downloaded") or 0)

        if status == "pulling" and total > 0:
            percent = int(downloaded * 100 / total)
            if percent != state["last_percent"]:
                print(
                    f"\r{STATUS_LABELS.get(status, status)}: {percent}%",
                    end="",
                    flush=True,
                )
                state["last_percent"] = percent
            state["last_status"] = status
            return

        if status != state["last_status"]:
            label = STATUS_LABELS.get(status, status)
            detail = current.get("detail", "")
            print(f"\n{label}: {detail}")
            state["last_status"] = status

    result = ensure_model(settings, progress=progress, allow_install=True)
    print()

    status = result.get("status")
    if status == "ready":
        print(f"Готово: модель {settings.llm_model} доступна локально.")
        return 0

    if status == "idle":
        print("Модель не загружена, автозагрузка выключена.")
        return 0

    print(
        "Не удалось подготовить модель Ollama: "
        + result.get("detail", "неизвестная ошибка"),
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
