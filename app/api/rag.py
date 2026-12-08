from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Lab
from app.providers.embeddings import EmbeddingError
from app.schemas.rag import IndexInfoOut, RagSearchResponse, RagSearchResult
from app.services import rag

router = APIRouter(tags=["rag"])


def _get_lab(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")
    return lab


@router.post("/api/labs/{lab_id}/index", response_model=IndexInfoOut)
def rebuild_index(
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    try:
        info = rag.build_index(db, settings, lab.id)
    except (rag.RagError, EmbeddingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IndexInfoOut(**asdict(info))


@router.get("/api/labs/{lab_id}/index", response_model=IndexInfoOut)
def index_status(
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    try:
        info = rag.get_index_info(db, settings, lab.id)
    except EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IndexInfoOut(**asdict(info))


@router.delete("/api/labs/{lab_id}/index", status_code=status.HTTP_204_NO_CONTENT)
def drop_index(
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    rag.delete_index(settings, lab.id)
    return None


@router.get("/api/labs/{lab_id}/search", response_model=RagSearchResponse)
def search_lab(
    lab_id: int,
    q: str = Query(min_length=1, max_length=1000),
    k: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    if not q.strip():
        raise HTTPException(status_code=400, detail="Поисковый запрос не может быть пустым")

    try:
        results = rag.search(db, settings, lab.id, q, k=k)
    except rag.RagIndexError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (rag.RagError, EmbeddingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RagSearchResponse(
        query=q,
        results=[RagSearchResult(**asdict(result)) for result in results],
    )
