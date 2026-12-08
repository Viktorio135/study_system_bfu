from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class ASRResultOut(BaseModel):
    text: str
    provider: str
    model: str


class ASRInfo(BaseModel):
    provider: str
    model: str


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text", mode="before")
    @classmethod
    def _clean(cls, value: object) -> object:
        if value is None:
            return value
        text = str(value).replace("\u00a0", " ").strip()
        if not text:
            raise ValueError("Текст для синтеза не может быть пустым")
        return text


class TTSInfo(BaseModel):
    provider: str
    server_synthesis: bool
