from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

from app.config import get_settings
from app.services.app_settings import effective_settings
from app.services.ollama_bootstrap import start_background


def _open_browser(url: str, delay: float = 1.5) -> None:
    time.sleep(delay)
    webbrowser.open_new_tab(url)


def main() -> None:
    settings = get_settings()
    settings.ensure_dirs()
    start_background(effective_settings(settings))

    if settings.open_browser and not settings.debug:
        threading.Thread(
            target=_open_browser,
            args=(settings.url,),
            daemon=True,
        ).start()

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_config=None,
    )


if __name__ == "__main__":
    main()
