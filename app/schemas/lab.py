from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.db.models import QuestionKind, QuestionSource


def _clean(value: object) -> str:
    return str(value).replace("\u00a0", " ").strip()


class LabCreate(BaseModel):
    number: int = Field(ge=1, le=999)
    title: str = Field(max_length=200)
    main_questions_count: int = Field(default=3, ge=1, le=50)
    max_followups: int = Field(default=2, ge=0, le=10)

    @field_validator("title", mode="before")
    @classmethod
    def _normalize_title(cls, value: object, info: ValidationInfo) -> str:
        if value is None or not _clean(value):
            raise ValueError("Название лабораторной работы обязательно")
        return _clean(value)


class LabUpdate(BaseModel):
    number: int | None = Field(default=None, ge=1, le=999)
    title: str | None = Field(default=None, max_length=200)
    main_questions_count: int | None = Field(default=None, ge=1, le=50)
    max_followups: int | None = Field(default=None, ge=0, le=10)

    @field_validator("title", mode="before")
    @classmethod
    def _normalize_title(cls, value: object, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("Название лабораторной работы не может быть пустым")
        return cleaned


class LabOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: int
    title: str
    main_questions_count: int
    max_followups: int
    question_count: int = 0
    manuals_count: int = 0
    created_at: datetime
    updated_at: datetime


class LabList(BaseModel):
    items: list[LabOut]
    total: int


class LabReadinessOut(BaseModel):
    lab_id: int
    chunk_count: int
    question_count: int
    ready: bool
    issues: list[str]


class QuestionCreate(BaseModel):
    text: str = Field(max_length=2000)
    reference_answer: str | None = Field(default=None, max_length=5000)
    criteria: dict[str, Any] | None = None
    position: int | None = Field(default=None, ge=1)

    @field_validator("text", mode="before")
    @classmethod
    def _normalize_text(cls, value: object, info: ValidationInfo) -> str:
        if value is None or not _clean(value):
            raise ValueError("Текст вопроса обязателен")
        return _clean(value)

    @field_validator("reference_answer", mode="before")
    @classmethod
    def _normalize_answer(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean(value) or None


class QuestionUpdate(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    reference_answer: str | None = Field(default=None, max_length=5000)
    criteria: dict[str, Any] | None = None

    @field_validator("text", mode="before")
    @classmethod
    def _normalize_text(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("Текст вопроса не может быть пустым")
        return cleaned

    @field_validator("reference_answer", mode="before")
    @classmethod
    def _normalize_answer(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean(value) or None


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lab_id: int
    text: str
    kind: QuestionKind
    source: QuestionSource
    reference_answer: str | None
    criteria: dict[str, Any] | None
    position: int | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class QuestionList(BaseModel):
    items: list[QuestionOut]
    total: int


class QuestionImportResult(BaseModel):
    imported: int
    skipped: int
    total: int
