from __future__ import annotations

import base64
import binascii
from dataclasses import asdict
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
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
from app.services import audio_store, defense
from app.services.audio import MAX_AUDIO_SIZE, AudioProcessingError, convert_to_wav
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

    if not payload.group_name or not payload.group_name.strip():
        raise HTTPException(
            status_code=409,
            detail=(
                "Не подтверждена учебная группа студента. "
                "Пройдите идентификацию заново."
            ),
        )
    if student.group_name.casefold() != payload.group_name.strip().casefold():
        raise HTTPException(
            status_code=409,
            detail="Учебная группа не совпадает с данными студента.",
        )

    lab = db.get(Lab, payload.lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")

    intro_audio = None
    if payload.intro_audio_base64:
        try:
            content = base64.b64decode(payload.intro_audio_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail="Некорректные данные аудио вступления"
            ) from exc
        wav_bytes = b""
        if payload.intro_audio_wav_base64:
            try:
                wav_bytes = base64.b64decode(
                    payload.intro_audio_wav_base64,
                    validate=True,
                )
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(
                    status_code=400, detail="Некорректные данные WAV вступления"
                ) from exc
        intro_audio = AnswerAudio(
            content=content,
            suffix=payload.intro_audio_suffix or ".webm",
            wav_bytes=wav_bytes,
        )

    try:
        state = defense.start_attempt(
            db,
            settings,
            student,
            lab,
            intro_audio=intro_audio,
        )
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
    if defense.async_processing_enabled(settings):
        text = None
        wav_bytes = b""
    else:
        try:
            transcription = transcribe_bytes(content, suffix, settings)
        except (AudioProcessingError, ASRError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        text = transcription.text
        wav_bytes = transcription.wav_bytes

    try:
        state = defense.submit_answer(
            db,
            settings,
            attempt,
            text,
            audio=AnswerAudio(
                content=content,
                suffix=suffix,
                wav_bytes=wav_bytes,
            ),
        )
    except defense.DefenseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _to_out(state)


@router.get("/{attempt_id}/assistant-audio/{cluster}")
def get_assistant_audio(
    attempt_id: int,
    cluster: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    path = audio_store.attempt_stem_path(settings, attempt.id, cluster)
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Аудио реплики ассистента недоступно.",
        )
    return FileResponse(
        path,
        media_type="audio/wav",
        filename=path.name,
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.post("/{attempt_id}/assistant-audio", status_code=status.HTTP_204_NO_CONTENT)
async def upload_assistant_audio(
    attempt_id: int,
    file: UploadFile = File(...),
    cluster: str = Form(default=""),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    attempt = _get_attempt(db, attempt_id)
    if not file.filename:
        raise HTTPException(status_code=400, detail="Не указано имя файла")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Аудиофайл пуст")
    if len(content) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Аудиофайл больше 25 МБ")

    suffix = Path(file.filename).suffix.lower() or ".webm"
    try:
        wav_bytes = convert_to_wav(content, suffix, settings.ffmpeg_binary)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Не удалось обработать реплику ассистента: {exc}",
        ) from exc

    try:
        audio_store.save_attempt_stem_audio(
            settings,
            attempt.id,
            cluster or "assistant",
            wav_bytes,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Не удалось сохранить реплику ассистента: {exc}",
        ) from exc

    return None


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
