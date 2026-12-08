from __future__ import annotations

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.app_settings import effective_settings


def runtime_settings(
    settings: Settings = Depends(get_settings),
) -> Settings:
    return effective_settings(settings)
