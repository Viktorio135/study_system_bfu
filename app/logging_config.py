from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.config import Settings

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_CONFIGURED = False


def setup_logging(settings: Settings) -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    formatter = logging.Formatter(_FORMAT)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    app_handler = RotatingFileHandler(
        settings.logs_dir / "app.log",
        maxBytes=5_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    app_handler.setFormatter(formatter)
    root.addHandler(app_handler)

    defense = logging.getLogger("defense")
    defense.setLevel(logging.INFO)
    defense.propagate = False
    defense.handlers.clear()

    defense_handler = RotatingFileHandler(
        settings.logs_dir / "defense.log",
        maxBytes=5_000_000,
        backupCount=10,
        encoding="utf-8",
    )
    defense_handler.setFormatter(formatter)
    defense.addHandler(defense_handler)
    defense.addHandler(console)

    _CONFIGURED = True
