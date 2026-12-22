from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Attempt, AttemptStatus, Student
from app.schemas.attempts import (
    AttemptAnswerOut,
    AttemptDetailOut,
    AttemptDynamicsOut,
    AttemptDynamicsPointOut,
    AttemptListOut,
    AttemptStatsLabOut,
    AttemptStatsOut,
    AttemptSummaryOut,
    GradeCorrectionRequest,
)
from app.services import attempts as attempt_service
from app.services import audio_store, protocol

router = APIRouter(prefix="/api/attempts", tags=["attempts"])


def _get_attempt(db: Session, attempt_id: int) -> Attempt:
    attempt = db.get(Attempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Попытка защиты не найдена")
    return attempt


def _summary(attempt: Attempt) -> AttemptSummaryOut:
    return AttemptSummaryOut(
        id=attempt.id,
        student_id=attempt.student_id,
        student_name=attempt.student.full_name,
        group_name=attempt.student.group_name,
        lab_id=attempt.lab_id,
        lab_number=attempt.lab.number,
        lab_title=attempt.lab.title,
        attempt_number=attempt.attempt_number,
        status=attempt.status,
        datetime_start=attempt.datetime_start,
        datetime_end=attempt.datetime_end,
        final_grade=attempt.final_grade,
        needs_review=attempt.needs_review,
        manually_corrected=attempt.manually_corrected,
    )


def _detail(
    db: Session,
    attempt: Attempt,
    settings: Settings,
) -> AttemptDetailOut:
    answers = attempt_service.list_answers(db, attempt.id)
    state = attempt.state or {}
    correction = state.get("manual_correction")

    txt_path, pdf_path = protocol.protocol_paths(settings, attempt.id)
    wav_path = audio_store.resolve_audio_path(attempt.audio_wav_path, settings)
    webm_path = audio_store.resolve_audio_path(attempt.audio_path, settings)

    return AttemptDetailOut(
        **_summary(attempt).model_dump(),
        justification=attempt.justification,
        answers=[AttemptAnswerOut.from_answer(answer) for answer in answers],
        manual_correction=correction if isinstance(correction, dict) else None,
        has_audio=bool(wav_path and wav_path.exists()),
        has_audio_webm=bool(
            webm_path
            and webm_path.exists()
            and webm_path.suffix.lower() in {".webm", ".ogg"}
        ),
        has_protocol=txt_path.exists(),
        has_protocol_pdf=pdf_path.exists(),
    )


@router.get("", response_model=AttemptListOut)
def list_attempts(
    student_id: int | None = None,
    lab_id: int | None = None,
    q: str = "",
    group: str = "",
    status: AttemptStatus | None = None,
    needs_review: bool | None = None,
    sort: Literal["date_desc", "date_asc", "grade_desc", "grade_asc"] = "date_desc",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = attempt_service.list_attempts(
        db,
        student_id=student_id,
        lab_id=lab_id,
        q=q,
        group=group,
        status=status,
        needs_review=needs_review,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return AttemptListOut(
        items=[_summary(attempt) for attempt in items],
        total=total,
    )


@router.get("/stats", response_model=AttemptStatsOut)
def get_attempt_stats(db: Session = Depends(get_db)):
    totals, labs = attempt_service.lab_stats(db)
    return AttemptStatsOut(
        total_attempts=totals["total_attempts"],
        completed=totals["completed"],
        needs_review=totals["needs_review"],
        labs=[AttemptStatsLabOut(**item) for item in labs],
    )


@router.get("/dynamics", response_model=AttemptDynamicsOut)
def get_grade_dynamics(
    student_id: int,
    lab_id: int | None = None,
    db: Session = Depends(get_db),
):
    if db.get(Student, student_id) is None:
        raise HTTPException(status_code=404, detail="Студент не найден")

    points = attempt_service.grade_dynamics(db, student_id, lab_id)
    return AttemptDynamicsOut(
        student_id=student_id,
        lab_id=lab_id,
        points=[AttemptDynamicsPointOut(**point) for point in points],
    )


@router.get("/{attempt_id}", response_model=AttemptDetailOut)
def get_attempt(
    attempt_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    return _detail(db, _get_attempt(db, attempt_id), settings)


@router.patch("/{attempt_id}/grade", response_model=AttemptDetailOut)
def correct_grade(
    attempt_id: int,
    payload: GradeCorrectionRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    if attempt.status != AttemptStatus.completed:
        raise HTTPException(
            status_code=409,
            detail="Скорректировать оценку можно только у завершённой попытки.",
        )

    try:
        attempt_service.apply_correction(
            db,
            attempt,
            payload.final_grade,
            payload.justification,
        )
        protocol.reset_protocol(db, settings, attempt)
        db.commit()
    except attempt_service.AttemptError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _detail(db, attempt, settings)


@router.get("/{attempt_id}/protocol")
def download_protocol(
    attempt_id: int,
    format: Literal["txt", "pdf"] = "txt",
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    txt_path, pdf_path = protocol.ensure_protocol(db, settings, attempt)
    db.commit()

    if format == "pdf":
        if pdf_path is None or not pdf_path.exists():
            raise HTTPException(
                status_code=409,
                detail="PDF-протокол не сформирован. Проверьте журнал.",
            )
        path: Path = pdf_path
        media_type = "application/pdf"
    else:
        path = txt_path
        media_type = "text/plain; charset=utf-8"

    return FileResponse(
        path,
        media_type=media_type,
        filename=f"protocol_attempt_{attempt.id}.{format}",
    )


@router.get("/{attempt_id}/audio")
def download_audio(
    attempt_id: int,
    format: Literal["wav", "webm"] = "wav",
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    audio_store.ensure_attempt_audio(db, settings, attempt)
    db.commit()

    if format == "webm":
        path = audio_store.resolve_audio_path(attempt.audio_path, settings)
        media_type = "audio/webm"
        suffix = "webm"
    else:
        path = audio_store.resolve_audio_path(attempt.audio_wav_path, settings)
        media_type = "audio/wav"
        suffix = "wav"

    if path is None or not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Аудиозапись для этой попытки недоступна.",
        )

    return FileResponse(
        path,
        media_type=media_type,
        filename=f"attempt_{attempt.id}.{suffix}",
        headers={"Cache-Control": "no-store, max-age=0"},
    )
