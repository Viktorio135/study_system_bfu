from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings, get_settings
from app.db.base import get_db
from app.schemas.settings import (
    ComponentStatus,
    OllamaBootstrapOut,
    SettingsOut,
    SettingsStatusOut,
    SettingsUpdate,
)
from app.services.app_settings import (
    MUTABLE_FIELDS,
    SettingsError,
    effective_settings,
    overrides_path,
    reset_settings,
    save_settings,
)
from app.services.ollama_bootstrap import (
    get_bootstrap_state,
    start_background,
)
from app.services.system_status import collect_status
from app.ssl_config import configure_ssl_certificates

router = APIRouter(prefix="/api/settings", tags=["settings"])

FIELDS = sorted(MUTABLE_FIELDS)


def _payload(settings: Settings) -> SettingsOut:
    values = {field: getattr(settings, field) for field in FIELDS}
    read_only = {
        "app_name": settings.app_name,
        "version": settings.version,
        "host": settings.host,
        "port": settings.port,
        "base_dir": str(settings.base_dir),
        "storage_dir": str(settings.storage_dir),
        "database_path": str(settings.db_path),
        "log_level": settings.log_level,
        "open_browser": settings.open_browser,
        "llm_api_key_configured": bool(settings.llm_api_key),
        "overrides_file": str(overrides_path(settings)),
    }
    return SettingsOut(settings=values, read_only=read_only)


@router.get("", response_model=SettingsOut)
def read_settings(settings: Settings = Depends(get_settings)):
    return _payload(effective_settings(settings))


@router.put("", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate,
    settings: Settings = Depends(get_settings),
):
    updates = payload.model_dump(exclude_unset=True)
    try:
        updated = save_settings(settings, updates)
    except SettingsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    configure_ssl_certificates(updated.ssl_cert_file)
    if updated.llm_provider.strip().lower() == "ollama":
        start_background(updated)
    return _payload(updated)


@router.post("/reset", response_model=SettingsOut)
def reset_settings_endpoint(settings: Settings = Depends(get_settings)):
    reset = reset_settings(settings)
    configure_ssl_certificates(reset.ssl_cert_file)
    if reset.llm_provider.strip().lower() == "ollama":
        start_background(reset)
    return _payload(reset)


@router.get("/status", response_model=SettingsStatusOut)
def settings_status(
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    if settings.llm_provider.strip().lower() == "ollama":
        start_background(settings)

    data = collect_status(db, settings)
    bootstrap = get_bootstrap_state()
    return SettingsStatusOut(
        components=[ComponentStatus(**item) for item in data["components"]],
        versions=data["versions"],
        models=data["models"],
        ollama_bootstrap=OllamaBootstrapOut(**bootstrap),
    )
