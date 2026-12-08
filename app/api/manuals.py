from __future__ import annotations

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Lab, Manual
from app.schemas.manual import (
    ChunkList,
    ChunkOut,
    LabRef,
    ManualList,
    ManualOut,
)
from app.services import manuals as manual_service
from app.services import rag
from app.services.manuals import MAX_MANUAL_SIZE, ManualError

router = APIRouter(tags=["manuals"])


def _get_manual(db: Session, manual_id: int) -> Manual:
    manual = db.get(Manual, manual_id)
    if manual is None:
        raise HTTPException(status_code=404, detail="Методичка не найдена")
    return manual


def _get_lab(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")
    return lab


def _manual_out(manual: Manual, chunk_count: int) -> ManualOut:
    return ManualOut.model_validate(manual).model_copy(
        update={
            "chunk_count": chunk_count,
            "labs": [LabRef.model_validate(lab) for lab in manual.labs],
        }
    )


@router.get("/api/manuals", response_model=ManualList)
def list_manuals(
    q: str = "",
    lab_id: int | None = None,
    db: Session = Depends(get_db),
):
    items = manual_service.list_manuals(db, q=q, lab_id=lab_id)
    counts = manual_service.chunk_counts(db, [manual.id for manual in items])
    return ManualList(
        items=[_manual_out(manual, counts.get(manual.id, 0)) for manual in items],
        total=len(items),
    )


@router.post(
    "/api/manuals",
    response_model=ManualOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_manual(
    file: UploadFile = File(...),
    title: str = Form(""),
    lab_id: int | None = Form(default=None),
    local_only: bool = Form(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Не указано имя файла")

    lab = _get_lab(db, lab_id) if lab_id is not None else None

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Файл пуст")
    if len(content) > MAX_MANUAL_SIZE:
        raise HTTPException(status_code=413, detail="Файл больше 50 МБ")

    try:
        manual = manual_service.create_manual(
            db,
            settings,
            file.filename,
            content,
            title=title,
            lab=lab,
            local_only=local_only,
        )
    except ManualError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if lab is not None:
        rag.invalidate_lab_index(settings, lab.id)

    return _manual_out(manual, manual_service.chunk_count(db, manual.id))


@router.get("/api/labs/{lab_id}/manuals", response_model=ManualList)
def list_lab_manuals(lab_id: int, db: Session = Depends(get_db)):
    lab = _get_lab(db, lab_id)
    items = manual_service.list_manuals(db, lab_id=lab.id)
    counts = manual_service.chunk_counts(db, [manual.id for manual in items])
    return ManualList(
        items=[_manual_out(manual, counts.get(manual.id, 0)) for manual in items],
        total=len(items),
    )


@router.get("/api/manuals/{manual_id}", response_model=ManualOut)
def get_manual(manual_id: int, db: Session = Depends(get_db)):
    manual = _get_manual(db, manual_id)
    return _manual_out(manual, manual_service.chunk_count(db, manual.id))


@router.get("/api/manuals/{manual_id}/chunks", response_model=ChunkList)
def list_manual_chunks(
    manual_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    manual = _get_manual(db, manual_id)
    items, total = manual_service.list_chunks(db, manual.id, limit=limit, offset=offset)
    return ChunkList(
        items=[ChunkOut.model_validate(chunk) for chunk in items],
        total=total,
    )


@router.post(
    "/api/manuals/{manual_id}/labs/{lab_id}",
    response_model=ManualOut,
)
def attach_manual(
    manual_id: int,
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    manual = _get_manual(db, manual_id)
    lab = _get_lab(db, lab_id)
    manual_service.attach_to_lab(db, manual, lab)
    rag.invalidate_lab_index(settings, lab.id)
    return _manual_out(manual, manual_service.chunk_count(db, manual.id))


@router.delete(
    "/api/manuals/{manual_id}/labs/{lab_id}",
    response_model=ManualOut,
)
def detach_manual(
    manual_id: int,
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    manual = _get_manual(db, manual_id)
    lab = _get_lab(db, lab_id)
    manual_service.detach_from_lab(db, manual, lab)
    rag.invalidate_lab_index(settings, lab.id)
    return _manual_out(manual, manual_service.chunk_count(db, manual.id))


@router.delete("/api/manuals/{manual_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_manual(
    manual_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    manual = _get_manual(db, manual_id)
    lab_ids = [lab.id for lab in manual.labs]
    manual_service.delete_manual(db, settings, manual)
    rag.invalidate_lab_indexes(settings, lab_ids)
    return None
