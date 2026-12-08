from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum as PyEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ManualFormat(PyEnum):
    pdf = "pdf"
    docx = "docx"
    txt = "txt"


class ManualStatus(PyEnum):
    uploaded = "uploaded"
    processing = "processing"
    processed = "processed"
    failed = "failed"


class QuestionKind(PyEnum):
    main = "main"
    followup_template = "followup_template"


class QuestionSource(PyEnum):
    teacher = "teacher"
    llm = "llm"


class AttemptStatus(PyEnum):
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


lab_manuals = Table(
    "lab_manuals",
    Base.metadata,
    Column("lab_id", ForeignKey("labs.id", ondelete="CASCADE"), primary_key=True),
    Column("manual_id", ForeignKey("manuals.id", ondelete="CASCADE"), primary_key=True),
)


class Student(TimestampMixin, Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint(
            "last_name",
            "first_name",
            "middle_name",
            "group_name",
            name="uq_students_full_name",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    middle_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    group_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    attempts: Mapped[list[Attempt]] = relationship(back_populates="student")

    @property
    def full_name(self) -> str:
        parts = (self.last_name, self.first_name, self.middle_name)
        return " ".join(part for part in parts if part)


class Lab(TimestampMixin, Base):
    __tablename__ = "labs"
    __table_args__ = (
        UniqueConstraint("number", name="uq_labs_number"),
        CheckConstraint("main_questions_count >= 1", name="ck_labs_main_questions_positive"),
        CheckConstraint("max_followups >= 0", name="ck_labs_followups_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    main_questions_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_followups: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    manuals: Mapped[list[Manual]] = relationship(
        secondary=lab_manuals,
        back_populates="labs",
    )
    questions: Mapped[list[Question]] = relationship(
        back_populates="lab",
        cascade="all, delete-orphan",
    )
    attempts: Mapped[list[Attempt]] = relationship(back_populates="lab")


class Manual(TimestampMixin, Base):
    __tablename__ = "manuals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    format: Mapped[ManualFormat] = mapped_column(
        Enum(ManualFormat, name="manual_format", native_enum=False, length=16),
        nullable=False,
    )
    status: Mapped[ManualStatus] = mapped_column(
        Enum(ManualStatus, name="manual_status", native_enum=False, length=32),
        nullable=False,
        default=ManualStatus.uploaded,
        index=True,
    )
    local_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    labs: Mapped[list[Lab]] = relationship(secondary=lab_manuals, back_populates="manuals")
    chunks: Mapped[list[ManualChunk]] = relationship(
        back_populates="manual",
        cascade="all, delete-orphan",
        order_by="ManualChunk.chunk_index",
    )


class ManualChunk(Base):
    __tablename__ = "manual_chunks"
    __table_args__ = (
        UniqueConstraint("manual_id", "chunk_index", name="uq_manual_chunks_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    manual_id: Mapped[int] = mapped_column(
        ForeignKey("manuals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    heading: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    manual: Mapped[Manual] = relationship(back_populates="chunks")


class Question(TimestampMixin, Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lab_id: Mapped[int] = mapped_column(
        ForeignKey("labs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[QuestionKind] = mapped_column(
        Enum(QuestionKind, name="question_kind", native_enum=False, length=32),
        nullable=False,
        default=QuestionKind.main,
    )
    source: Mapped[QuestionSource] = mapped_column(
        Enum(QuestionSource, name="question_source", native_enum=False, length=32),
        nullable=False,
        default=QuestionSource.teacher,
    )
    reference_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    criteria: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    lab: Mapped[Lab] = relationship(back_populates="questions")
    answers: Mapped[list[Answer]] = relationship(back_populates="question")


class Attempt(TimestampMixin, Base):
    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "lab_id",
            "attempt_number",
            name="uq_attempts_number",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id"), nullable=False, index=True
    )
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[AttemptStatus] = mapped_column(
        Enum(AttemptStatus, name="attempt_status", native_enum=False, length=32),
        nullable=False,
        default=AttemptStatus.in_progress,
    )
    datetime_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    datetime_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    audio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    audio_wav_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    protocol_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    final_grade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    manually_corrected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    state: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    state: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    student: Mapped[Student] = relationship(back_populates="attempts")
    lab: Mapped[Lab] = relationship(back_populates="attempts")
    answers: Mapped[list[Answer]] = relationship(
        back_populates="attempt",
        cascade="all, delete-orphan",
        order_by="Answer.timestamp",
    )


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_answer_id: Mapped[int | None] = mapped_column(
        ForeignKey("answers.id", ondelete="CASCADE"), nullable=True
    )
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_followup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recognized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    intermediate_grade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    audio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    attempt: Mapped[Attempt] = relationship(back_populates="answers")
    question: Mapped[Question | None] = relationship(back_populates="answers")
    parent: Mapped[Answer | None] = relationship(
        remote_side="Answer.id",
        back_populates="children",
    )
    children: Mapped[list[Answer]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
