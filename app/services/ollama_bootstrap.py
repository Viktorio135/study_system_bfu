from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path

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
        if name.startswith(f"{wanted}-") or name.startswith(f"{wanted}:"):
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


def _find_ollama_binary() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found

    candidates = [
        Path("/opt/homebrew/bin/ollama"),
        Path("/usr/local/bin/ollama"),
        Path("/Applications/Ollama.app/Contents/Resources/ollama"),
        Path.home()
        / "Applications"
        / "Ollama.app"
        / "Contents"
        / "Resources"
        / "ollama",
    ]

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(
            Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe"
        )

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _install_ollama(settings: Settings) -> bool:
    system = platform.system().lower()
    model = settings.llm_model

    if system == "darwin":
        brew = shutil.which("brew")
        if brew is None:
            _set_state(
                "error",
                "Homebrew не найден. Установите Homebrew или Ollama с ollama.com.",
                model=model,
            )
            return False
        command = [brew, "install", "ollama"]
        detail = "устанавливаю Ollama через Homebrew"
    elif system == "linux":
        curl = shutil.which("curl")
        if curl is None:
            _set_state(
                "error",
                "curl не найден. Установите Ollama с ollama.com.",
                model=model,
            )
            return False
        command = [
            "sh",
            "-c",
            "curl -fsSL https://ollama.com/install.sh | sh",
        ]
        detail = "устанавливаю Ollama официальным скриптом"
    elif system == "windows":
        winget = shutil.which("winget")
        if winget is None:
            _set_state(
                "error",
                "winget не найден. Установите Ollama с ollama.com.",
                model=model,
            )
            return False
        command = [
            winget,
            "install",
            "--id",
            "Ollama.Ollama",
            "-e",
            "--accept-source-agreements",
            "--accept-package-agreements",
        ]
        detail = "устанавливаю Ollama через winget"
    else:
        _set_state(
            "error",
            f"Автоустановка Ollama не поддержана на {platform.system()}.",
            model=model,
        )
        return False

    _set_state("installing", detail, model=model)

    try:
        result = subprocess.run(command, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        _set_state(
            "error",
            f"не удалось установить Ollama: {exc}",
            model=model,
        )
        return False

    if result.returncode != 0:
        _set_state(
            "error",
            "установка Ollama завершилась ошибкой (код "
            f"{result.returncode}). Установите её вручную.",
            model=model,
        )
        return False

    if _find_ollama_binary() is None:
        _set_state(
            "error",
            "Ollama установлена, но команда ollama не найдена в PATH. "
            "Перезапустите терминал или укажите путь вручную.",
            model=model,
        )
        return False

    return True


def _start_ollama() -> bool:
    binary = _find_ollama_binary()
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
    import time

    attempts = 3
    last_error = ""

    for attempt in range(1, attempts + 1):
        _set_state(
            "pulling",
            f"скачиваю модель {model} (попытка {attempt}/{attempts})",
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
        except httpx.HTTPStatusError as exc:
            last_error = str(exc)
            status_code = exc.response.status_code
            logger.warning(
                "Ollama pull HTTP %s (попытка %s): %s",
                status_code,
                attempt,
                exc,
            )
            if 400 <= status_code < 500:
                break
        except Exception as exc:
            last_error = str(exc)
            logger.warning(
                "Не удалось скачать модель Ollama %s (попытка %s/%s): %s",
                model,
                attempt,
                attempts,
                exc,
            )

        else:
            _set_state("ready", f"модель {model} загружена", model=model)
            _notify(progress)
            return

        if attempt < attempts:
            time.sleep(min(5 * attempt, 15))

    _set_state(
        "error",
        f"не удалось скачать модель {model}: {last_error}. "
        "Проверьте интернет/прокси/VPN и повторите: "
        "python -m app.ollama_setup",
        model=model,
    )
    _notify(progress)


def ensure_model(
    settings: Settings,
    progress=None,
    allow_install: bool = False,
) -> dict:
    base_url = normalize_ollama_base_url(settings.llm_base_url)
    model = settings.llm_model.strip()

    _set_state(
        "checking",
        f"проверяю Ollama по адресу {base_url}",
        model=model,
    )
    _notify(progress)

    names = _fetch_models(base_url)

    if (
        names is None
        and allow_install
        and settings.llm_auto_install
        and _find_ollama_binary() is None
    ):
        if not _install_ollama(settings):
            _notify(progress)
            return get_bootstrap_state()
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
                "ollama не найдена. Установите Ollama (ollama.com) "
                "или запустите run.sh для автоустановки.",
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
        ensure_model(settings, allow_install=False)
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
