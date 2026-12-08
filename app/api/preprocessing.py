from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Lab
from app.schemas.preprocessing import PreprocessResult
from app.services.preprocessing import PreprocessError, preprocess_lab

router = APIRouter(tags=["preprocessing"])


def _get_lab(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")
    return lab


@router.post("/api/labs/{lab_id}/preprocess", response_model=PreprocessResult)
def preprocess_questions(
    lab_id: int,
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    try:
        outcome = preprocess_lab(db, settings, lab, force=force)
    except PreprocessError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return PreprocessResult(
        target=outcome.target,
        generated=outcome.generated,
        total_questions=outcome.total_questions,
        provider=outcome.provider,
        model=outcome.model,
        fallback_used=outcome.fallback_used,
        warning=outcome.warning,
    )
