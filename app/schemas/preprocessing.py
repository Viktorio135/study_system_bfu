from __future__ import annotations

from pydantic import BaseModel, Field, ValidationInfo, field_validator


class GeneratedCriteria(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    required_points: list[str] = Field(default_factory=list)
    weight: float = 1.0

    @field_validator("keywords", "required_points", mode="before")
    @classmethod
    def _coerce_list(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []


class GeneratedQuestion(BaseModel):
    text: str = Field(min_length=5, max_length=2000)
    reference_answer: str = Field(min_length=5, max_length=5000)
    criteria: GeneratedCriteria = Field(default_factory=GeneratedCriteria)

    @field_validator("text", "reference_answer", mode="before")
    @classmethod
    def _clean(cls, value: object, info: ValidationInfo) -> object:
        if value is None:
            return value
        text = str(value).replace("\u00a0", " ").strip()
        if not text:
            raise ValueError(f"Поле «{info.field_name}» не может быть пустым")
        return text


class GeneratedQuestionList(BaseModel):
    questions: list[GeneratedQuestion] = Field(min_length=1, max_length=60)


class PreprocessResult(BaseModel):
    target: int
    generated: int
    total_questions: int
    provider: str
    model: str
    fallback_used: bool
    warning: str | None = None
