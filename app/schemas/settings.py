from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asr_provider: Literal["mock", "faster_whisper"] | None = None
    asr_model: str | None = Field(default=None, max_length=200)
    asr_device: str | None = Field(default=None, max_length=50)
    asr_compute_type: str | None = Field(default=None, max_length=50)
    asr_language: str | None = Field(default=None, max_length=10)
    asr_mock_text: str | None = Field(default=None, max_length=2000)

    llm_provider: Literal["mock", "ollama", "external"] | None = None
    llm_model: str | None = Field(default=None, max_length=200)
    llm_base_url: str | None = Field(default=None, max_length=500)
    llm_timeout: float | None = Field(default=None, ge=1, le=600)
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_max_retries: int | None = Field(default=None, ge=0, le=5)
    llm_auto_pull: bool | None = None
    llm_auto_start: bool | None = None
    llm_auto_install: bool | None = None
    allow_external_llm: bool | None = None
    prompt_version: str | None = Field(default=None, max_length=50)

    embedding_provider: Literal["hashing", "sentence_transformers"] | None = None
    embedding_model: str | None = Field(default=None, max_length=300)
    embedding_dim: int | None = Field(default=None, ge=64, le=4096)

    tts_provider: Literal["browser", "piper"] | None = None
    piper_binary: str | None = Field(default=None, max_length=500)
    piper_model_path: str | None = Field(default=None, max_length=1000)

    ffmpeg_binary: str | None = Field(default=None, max_length=500)
    ssl_cert_file: str | None = Field(default=None, max_length=1000)


class SettingsOut(BaseModel):
    settings: dict[str, Any]
    read_only: dict[str, Any]


class ComponentStatus(BaseModel):
    name: str
    available: bool | None
    detail: str


class OllamaBootstrapOut(BaseModel):
    enabled: bool
    status: str
    model: str
    detail: str
    downloaded: int
    total: int
    updated_at: str


class SettingsStatusOut(BaseModel):
    components: list[ComponentStatus]
    versions: dict[str, str | None]
    models: dict[str, str]
    ollama_bootstrap: OllamaBootstrapOut
