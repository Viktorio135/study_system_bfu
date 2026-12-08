from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class IdentityTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text", mode="before")
    @classmethod
    def _clean(cls, value: object) -> object:
        if value is None:
            return value
        text = str(value).replace("\u00a0", " ").strip()
        if not text:
            raise ValueError("Текст не может быть пустым")
        return text


class IdentityStudentOut(BaseModel):
    id: int
    full_name: str
    group_name: str


class IdentityLabOut(BaseModel):
    id: int
    number: int
    title: str


class IdentityResult(BaseModel):
    recognized_text: str
    matched: bool
    confidence: float
    student: IdentityStudentOut | None
    lab: IdentityLabOut | None
    lab_number: int | None
    group: str | None
    ready: bool
    issues: list[str]
    asr_provider: str | None = None
    asr_model: str | None = None
