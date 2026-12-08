from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models import AttemptStatus


class AttemptAnswerOut(BaseModel):
    id: int
    question_text: str
    is_followup: bool
    recognized_text: str | None
    intermediate_grade: int | None
    needs_review: bool
    feedback: str = ""
    missing_points: list[str] = Field(default_factory=list)
    demonstrated: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)

    @classmethod
    def from_answer(cls, answer) -> AttemptAnswerOut:
        analysis = answer.analysis or {}
        return cls(
            id=answer.id,
            question_text=answer.question_text,
            is_followup=answer.is_followup,
            recognized_text=answer.recognized_text,
            intermediate_grade=answer.intermediate_grade,
            needs_review=answer.needs_review,
            feedback=str(analysis.get("feedback") or ""),
            missing_points=[
                str(item) for item in analysis.get("missing_points") or []
            ],
            demonstrated=[
                str(item) for item in analysis.get("demonstrated") or []
            ],
            contradictions=[
                str(item) for item in analysis.get("contradictions") or []
            ],
        )


class AttemptSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    student_name: str
    group_name: str
    lab_id: int
    lab_number: int
    lab_title: str
    attempt_number: int
    status: AttemptStatus
    datetime_start: datetime
    datetime_end: datetime | None
    final_grade: int | None
    needs_review: bool
    manually_corrected: bool


class AttemptDetailOut(AttemptSummaryOut):
    justification: str | None = None
    answers: list[AttemptAnswerOut] = Field(default_factory=list)
    manual_correction: dict[str, Any] | None = None
    has_audio: bool = False
    has_audio_webm: bool = False
    has_protocol: bool = False
    has_protocol_pdf: bool = False


class AttemptListOut(BaseModel):
    items: list[AttemptSummaryOut]
    total: int


class GradeCorrectionRequest(BaseModel):
    final_grade: int = Field(ge=2, le=5)
    justification: str | None = Field(default=None, max_length=4000)

    @field_validator("justification", mode="before")
    @classmethod
    def _clean(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).replace("\u00a0", " ").strip()
        return text or None


class AttemptStatsLabOut(BaseModel):
    lab_id: int
    lab_number: int
    lab_title: str
    attempts: int
    completed: int
    average_grade: float | None
    last_attempt_at: datetime | None


class AttemptStatsOut(BaseModel):
    total_attempts: int
    completed: int
    needs_review: int
    labs: list[AttemptStatsLabOut]


class AttemptDynamicsPointOut(BaseModel):
    attempt_id: int
    attempt_number: int
    lab_id: int
    datetime_start: datetime
    final_grade: int
    manually_corrected: bool


class AttemptDynamicsOut(BaseModel):
    student_id: int
    lab_id: int | None
    points: list[AttemptDynamicsPointOut]
