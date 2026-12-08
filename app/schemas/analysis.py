from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class AnalysisResult(BaseModel):
    correctness: int = Field(ge=1, le=5)
    completeness: int = Field(ge=1, le=5)
    grade: int = Field(ge=2, le=5)
    needs_followup: bool = False
    followup_question: str | None = Field(default=None, max_length=500)
    facts: list[str] = Field(default_factory=list)
    justification: str = Field(default="", max_length=2000)
    needs_review: bool = False

    @field_validator("facts", mode="before")
    @classmethod
    def _coerce_facts(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @field_validator("followup_question", mode="before")
    @classmethod
    def _clean_followup(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).replace("\u00a0", " ").strip()
        return text or None

    @field_validator("justification", mode="before")
    @classmethod
    def _clean_justification(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()
