from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Attempt, AttemptStatus, Lab, Student
from app.providers.asr import ASRError
from app.schemas.defense import (
    DefenseAnswerRequest,
    DefensePromptOut,
    DefenseStartRequest,
    DefenseStateOut,
)
from app.services import defense
from app.services.audio import MAX_AUDIO_SIZE, AudioProcessingError
from app.services.audio_store import AnswerAudio
from app.services.transcription import transcribe_bytes

router = APIRouter(prefix="/api/defense", tags=["defense"])


def _get_attempt(db: Session, attempt_id: int) -> Attempt:
    attempt = db.get(Attempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Попытка защиты не найдена")
    return attempt


def _to_out(state: defense.DefenseState) -> DefenseStateOut:
    prompt = None
    if state.prompt is not None:
        prompt = DefensePromptOut(**asdict(state.prompt))

    return DefenseStateOut(
        attempt_id=state.attempt_id,
        attempt_number=state.attempt_number,
        question_index=state.question_index,
        total_questions=state.total_questions,
        finished=state.finished,
        prompt=prompt,
        final_grade=state.final_grade,
        justification=state.justification,
    )


@router.post("/start", response_model=DefenseStateOut)
def start_defense(
    payload: DefenseStartRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    student = db.get(Student, payload.student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Студент не найден")

    lab = db.get(Lab, payload.lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")

    try:
        state = defense.start_attempt(db, settings, student, lab)
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _to_out(state)


@router.get("/{attempt_id}", response_model=DefenseStateOut)
def get_defense_state(attempt_id: int, db: Session = Depends(get_db)):
    attempt = _get_attempt(db, attempt_id)
    try:
        state = defense.get_state(db, attempt)
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_out(state)


@router.post("/{attempt_id}/answer", response_model=DefenseStateOut)
def submit_text_answer(
    attempt_id: int,
    payload: DefenseAnswerRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    try:
        state = defense.submit_answer(db, settings, attempt, payload.text)
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_out(state)


@router.post("/{attempt_id}/answer-audio", response_model=DefenseStateOut)
async def submit_audio_answer(
    attempt_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    if attempt.status != AttemptStatus.in_progress:
        raise HTTPException(status_code=409, detail="Попытка уже завершена.")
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

    try:
        state = defense.submit_answer(
            db,
            settings,
            attempt,
            transcription.text,
            audio=AnswerAudio(
                content=content,
                suffix=suffix,
                wav_bytes=transcription.wav_bytes,
            ),
        )
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _to_out(state)


@router.post(
    "/{attempt_id}/abort",
    response_model=DefenseStateOut,
    status_code=status.HTTP_200_OK,
)
def abort_defense(
    attempt_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    defense.abort_attempt(db, settings, attempt)
    try:
        state = defense.get_state(db, attempt)
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_out(state)
