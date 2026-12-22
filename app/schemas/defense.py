from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class AnswerAnalysis(BaseModel):
    verdict: Literal["correct", "partial", "incorrect"]
    score: float = Field(ge=0, le=1)
    completeness: float = Field(default=0.0, ge=0, le=1)
    confidence: float = Field(default=0.0, ge=0, le=1)
    demonstrated: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    feedback: str = ""
    needs_followup: bool = False
    followup_question: str | None = None
    followup_reason: str | None = None
    needs_review: bool = False

    @field_validator("demonstrated", "missing_points", mode="before")
    @classmethod
    def _coerce_list(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @model_validator(mode="after")
    def _normalize_followup(self) -> AnswerAnalysis:
        if self.followup_question:
            self.followup_question = self.followup_question.strip()
        if self.needs_followup and not self.followup_question:
            self.needs_followup = False
        return self


class DefenseStartRequest(BaseModel):
    student_id: int = Field(ge=1)
    lab_id: int = Field(ge=1)
    group_name: str | None = Field(default=None, max_length=100)
    intro_audio_base64: str | None = Field(default=None, max_length=4_000_000)
    intro_audio_suffix: str = Field(default=".webm", max_length=10)
    intro_audio_wav_base64: str | None = Field(default=None, max_length=4_000_000)


class DefenseAnswerRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)

    @field_validator("text", mode="before")
    @classmethod
    def _clean(cls, value: object) -> object:
        if value is None:
            return value
        text = str(value).replace("\u00a0", " ").strip()
        if not text:
            raise ValueError("Ответ не может быть пустым")
        return text


class DefensePromptOut(BaseModel):
    attempt_id: int
    attempt_number: int
    question_index: int
    total_questions: int
    stage: Literal["question", "followup"]
    text: str
    followup_number: int
    max_followups: int
    assistant_stem_cluster: str | None = None
    assistant_audio_url: str | None = None


class DefenseStateOut(BaseModel):
    attempt_id: int
    attempt_number: int
    question_index: int
    total_questions: int
    finished: bool
    prompt: DefensePromptOut | None
    final_grade: int | None = None
    justification: str | None = None
