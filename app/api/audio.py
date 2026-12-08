from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile

from app.api.deps import runtime_settings
from app.config import Settings
from app.providers.asr import ASRError, create_asr_provider
from app.providers.tts import TTSError, create_tts_provider
from app.schemas.audio import ASRInfo, ASRResultOut, TTSInfo, TTSRequest
from app.services.audio import MAX_AUDIO_SIZE, AudioProcessingError
from app.services.transcription import transcribe_bytes

router = APIRouter(tags=["audio"])


@router.get("/api/asr/info", response_model=ASRInfo)
def asr_info(settings: Settings = Depends(runtime_settings)):
    try:
        provider = create_asr_provider(settings)
    except ASRError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ASRInfo(provider=provider.name, model=provider.model)


@router.post("/api/asr/transcribe", response_model=ASRResultOut)
async def transcribe_audio(
    file: UploadFile = File(...),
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
        result = transcribe_bytes(content, suffix, settings)
    except (AudioProcessingError, ASRError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ASRResultOut(
        text=result.text,
        provider=result.provider,
        model=result.model,
    )


@router.get("/api/tts/info", response_model=TTSInfo)
def tts_info(settings: Settings = Depends(runtime_settings)):
    try:
        provider = create_tts_provider(settings)
    except TTSError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return TTSInfo(
        provider=provider.name,
        server_synthesis=provider.name != "browser",
    )


@router.post("/api/tts/synthesize")
def synthesize_speech(
    payload: TTSRequest,
    settings: Settings = Depends(runtime_settings),
):
    try:
        provider = create_tts_provider(settings)
    except TTSError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if provider.name == "browser":
        raise HTTPException(
            status_code=409,
            detail=(
                "Серверный TTS не настроен. Используйте браузерный speechSynthesis "
                "или настройте Piper."
            ),
        )

    try:
        audio = provider.synthesize(payload.text)
    except TTSError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return Response(content=audio, media_type="audio/wav")
