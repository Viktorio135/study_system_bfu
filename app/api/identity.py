from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.providers.asr import ASRError
from app.schemas.identity import (
    IdentityLabOut,
    IdentityResult,
    IdentityStudentOut,
    IdentityTextRequest,
)
from app.services.audio import MAX_AUDIO_SIZE, AudioProcessingError
from app.services.identity import IdentityOutcome, identify
from app.services.transcription import transcribe_bytes

router = APIRouter(prefix="/api/identity", tags=["identity"])


def _to_result(
    outcome: IdentityOutcome,
    provider: str | None = None,
    model: str | None = None,
) -> IdentityResult:
    student = None
    if outcome.student is not None:
        student = IdentityStudentOut(
            id=outcome.student.id,
            full_name=outcome.student.full_name,
            group_name=outcome.student.group_name,
        )

    lab = None
    if outcome.lab is not None:
        lab = IdentityLabOut(
            id=outcome.lab.id,
            number=outcome.lab.number,
            title=outcome.lab.title,
        )

    return IdentityResult(
        recognized_text=outcome.text,
        matched=outcome.student is not None,
        confidence=outcome.confidence,
        student=student,
        lab=lab,
        lab_number=outcome.lab_number,
        group=outcome.group,
        ready=outcome.ready,
        issues=outcome.issues,
        asr_provider=provider,
        asr_model=model,
    )


@router.post("/recognize", response_model=IdentityResult)
async def recognize_identity(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Не указано имя файла")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Аудиофайл пуст")
    if len(content) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Аудиофайл больше 25 МБ")

    suffix = Path(file.filename).suffix.lower()
    try:
        transcription = transcribe_bytes(content, suffix, settings)
    except (AudioProcessingError, ASRError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    outcome = identify(db, transcription.text)
    return _to_result(outcome, transcription.provider, transcription.model)


@router.post("/parse", response_model=IdentityResult)
def parse_identity(payload: IdentityTextRequest, db: Session = Depends(get_db)):
    outcome = identify(db, payload.text)
    return _to_result(outcome)
