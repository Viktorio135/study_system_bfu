from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
from datetime import UTC, datetime

import httpx

from app.config import Settings
from app.providers.llm import normalize_ollama_base_url

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_THREAD: threading.Thread | None = None
_STATE: dict = {
    "enabled": False,
    "status": "disabled",
    "model": "",
    "detail": "",
    "downloaded": 0,
    "total": 0,
    "updated_at": datetime.now(UTC).isoformat(),
}


def _set_state(
    status: str,
    detail: str,
    *,
    model: str = "",
    downloaded: int = 0,
    total: int = 0,
    enabled: bool = True,
) -> None:
    global _STATE
    with _LOCK:
        _STATE = {
            "enabled": enabled,
            "status": status,
            "model": model,
            "detail": detail,
            "downloaded": downloaded,
            "total": total,
            "updated_at": datetime.now(UTC).isoformat(),
        }


def get_bootstrap_state() -> dict:
    with _LOCK:
        return dict(_STATE)


def _model_present(model: str, names: list[str]) -> bool:
    wanted = model.strip()
    if not wanted:
        return False

    for name in names:
        if name == wanted or name == f"{wanted}:latest":
            return True
        if name.split(":", 1)[0] == wanted:
            return True
    return False


def _fetch_models(base_url: str) -> list[str] | None:
    try:
        response = httpx.get(f"{base_url}/api/tags", timeout=2.0)
        response.raise_for_status()
        data = response.json()
    except Exception:
        return None

    return [
        str(item.get("name", ""))
        for item in data.get("models", [])
        if isinstance(item, dict)
    ]


def _start_ollama() -> bool:
    binary = shutil.which("ollama")
    if binary is None:
        return False

    try:
        subprocess.Popen(
            [binary, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False
    return True


def _wait_models(base_url: str, timeout: float = 20.0) -> list[str] | None:
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        names = _fetch_models(base_url)
        if names is not None:
            return names
        time.sleep(0.5)
    return None


def _notify(progress) -> None:
    if progress is not None:
        progress(get_bootstrap_state())


def _pull_model(base_url: str, model: str, progress=None) -> None:
    _set_state(
        "pulling",
        f"скачиваю модель {model}",
        model=model,
    )
    _notify(progress)

    try:
        with httpx.stream(
            "POST",
            f"{base_url}/api/pull",
            json={"model": model, "stream": True},
            timeout=httpx.Timeout(10.0, read=None),
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if data.get("error"):
                    raise RuntimeError(str(data["error"]))

                completed = int(data.get("completed") or 0)
                total = int(data.get("total") or 0)
                status = str(data.get("status") or "скачивание модели")
                _set_state(
                    "pulling",
                    status,
                    model=model,
                    downloaded=completed,
                    total=total,
                )
                _notify(progress)
    except Exception as exc:
        logger.warning("Не удалось скачать модель Ollama %s: %s", model, exc)
        _set_state(
            "error",
            f"не удалось скачать модель {model}: {exc}",
            model=model,
        )
        _notify(progress)
        return

    _set_state("ready", f"модель {model} загружена", model=model)
    _notify(progress)


def ensure_model(settings: Settings, progress=None) -> dict:
    base_url = normalize_ollama_base_url(settings.llm_base_url)
    model = settings.llm_model.strip()

    _set_state(
        "checking",
        f"проверяю Ollama по адресу {base_url}",
        model=model,
    )
    _notify(progress)

    names = _fetch_models(base_url)
    if names is None:
        if not settings.llm_auto_start:
            _set_state(
                "error",
                f"Ollama не запущена ({base_url}). Запустите её вручную.",
                model=model,
            )
            _notify(progress)
            return get_bootstrap_state()

        _set_state(
            "starting",
            "Ollama не запущена, пробую запустить ollama serve",
            model=model,
        )
        _notify(progress)
        if not _start_ollama():
            _set_state(
                "error",
                "ollama не найдена в PATH. Установите Ollama с ollama.com.",
                model=model,
            )
            _notify(progress)
            return get_bootstrap_state()

        names = _wait_models(base_url)
        if names is None:
            _set_state(
                "error",
                f"Ollama не ответила на {base_url} после запуска.",
                model=model,
            )
            _notify(progress)
            return get_bootstrap_state()

    if _model_present(model, names):
        _set_state("ready", f"модель {model} уже загружена", model=model)
        _notify(progress)
        return get_bootstrap_state()

    if not settings.llm_auto_pull:
        _set_state(
            "idle",
            f"модель {model} не загружена (автозагрузка выключена)",
            model=model,
        )
        _notify(progress)
        return get_bootstrap_state()

    _pull_model(base_url, model, progress)
    return get_bootstrap_state()


def _bootstrap(settings: Settings) -> None:
    try:
        ensure_model(settings)
    except Exception as exc:
        logger.exception("Ошибка подготовки модели Ollama")
        _set_state("error", f"ошибка подготовки Ollama: {exc}")


def start_background(settings: Settings) -> None:
    global _THREAD

    if settings.llm_provider.strip().lower() != "ollama":
        _set_state(
            "disabled",
            "провайдер LLM не Ollama",
            enabled=False,
        )
        return

    if not settings.llm_auto_pull and not settings.llm_auto_start:
        _set_state(
            "idle",
            "автозагрузка и автозапуск Ollama выключены",
            model=settings.llm_model,
        )
        return

    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return
        thread = threading.Thread(
            target=_bootstrap,
            args=(settings,),
            name="ollama-bootstrap",
            daemon=True,
        )
        _THREAD = thread
        thread.start()
