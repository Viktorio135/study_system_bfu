from __future__ import annotations

from fastapi.templating import Jinja2Templates

from app.config import get_settings

_settings = get_settings()

templates = Jinja2Templates(directory=str(_settings.templates_dir))
templates.env.globals.update(
    app_name=_settings.app_name,
    app_version=_settings.version,
)
