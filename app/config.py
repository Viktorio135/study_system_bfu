from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="ASSISTANT_",
        extra="ignore",
    )

    app_name: str = "ИИ-ассистент преподавателя"
    version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = False
    open_browser: bool = True
    log_level: str = "INFO"

    embedding_provider: str = "hashing"
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dim: int = 512

    llm_provider: str = "ollama"
    llm_model: str = "qwen2.5:7b-instruct"
    llm_base_url: str = "http://127.0.0.1:11434"
    llm_api_key: str = ""
    llm_timeout: float = 120.0
    llm_temperature: float = 0.2
    llm_max_retries: int = 2
    llm_auto_pull: bool = True
    llm_auto_start: bool = True
    llm_auto_install: bool = True
    allow_external_llm: bool = False
    prompt_version: str = "v1"

    asr_provider: str = "faster_whisper"
    asr_model: str = "small"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    asr_language: str = "ru"
    asr_mock_text: str = (
        "Иванов Иван Иванович, группа ИУ7-11Б, лабораторная работа номер 1"
    )

    tts_provider: str = "browser"
    piper_binary: str = "piper"
    piper_model_path: str = ""

    ffmpeg_binary: str = "ffmpeg"
    ssl_cert_file: str = ""

    base_dir: Path = BASE_DIR
    storage_dir: Path = BASE_DIR / "storage"
    db_url: str | None = None

    @field_validator("base_dir", "storage_dir", mode="after")
    @classmethod
    def _resolve_path(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def templates_dir(self) -> Path:
        return self.base_dir / "app" / "templates"

    @property
    def static_dir(self) -> Path:
        return self.base_dir / "app" / "static"

    @property
    def db_dir(self) -> Path:
        return self.storage_dir / "db"

    @property
    def db_path(self) -> Path:
        return self.db_dir / "app.db"

    @property
    def database_url(self) -> str:
        return self.db_url or f"sqlite:///{self.db_path}"

    @property
    def manuals_dir(self) -> Path:
        return self.storage_dir / "manuals"

    @property
    def audio_dir(self) -> Path:
        return self.storage_dir / "audio"

    @property
    def protocols_dir(self) -> Path:
        return self.storage_dir / "protocols"

    @property
    def indexes_dir(self) -> Path:
        return self.storage_dir / "indexes"

    @property
    def logs_dir(self) -> Path:
        return self.storage_dir / "logs"

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def ensure_dirs(self) -> None:
        for path in (
            self.storage_dir,
            self.db_dir,
            self.manuals_dir,
            self.audio_dir,
            self.protocols_dir,
            self.indexes_dir,
            self.logs_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
