from __future__ import annotations

from fastapi.templating import Jinja2Templates

from app.config import get_settings

_settings = get_settings()


def _asset_version() -> str:
    try:
        latest = max(
            path.stat().st_mtime
            for path in _settings.static_dir.rglob("*")
            if path.is_file()
        )
    except (OSError, ValueError):
        return _settings.version
    return f"{_settings.version}-{int(latest)}"


templates = Jinja2Templates(directory=str(_settings.templates_dir))
templates.env.globals.update(
    app_name=_settings.app_name,
    app_version=_settings.version,
    asset_version=_asset_version(),
)
