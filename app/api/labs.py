from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import runtime_settings
from app.config import Settings
from app.db.base import get_db
from app.db.models import Lab, Question, QuestionKind, QuestionSource
from app.schemas.lab import (
    LabCreate,
    LabList,
    LabOut,
    LabReadinessOut,
    LabUpdate,
    QuestionCreate,
    QuestionImportResult,
    QuestionList,
    QuestionOut,
    QuestionUpdate,
)
from app.services import labs as lab_service
from app.services import questions as question_service
from app.services import rag
from app.services.question_io import QuestionImportError
from app.services.readiness import lab_readiness
from app.services.text_io import MAX_UPLOAD_SIZE

router = APIRouter(prefix="/api/labs", tags=["labs"])
questions_router = APIRouter(prefix="/api/questions", tags=["questions"])

DUPLICATE_NUMBER_MESSAGE = "Лабораторная работа с таким номером уже существует"


def _get_lab(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Лабораторная работа не найдена")
    return lab


def _get_question(db: Session, question_id: int) -> Question:
    question = db.get(Question, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    return question


def _lab_out(lab: Lab) -> LabOut:
    return LabOut.model_validate(lab).model_copy(
        update={
            "question_count": len(lab.questions),
            "manuals_count": len(lab.manuals),
        }
    )


@router.get("", response_model=LabList)
def list_labs(q: str = "", db: Session = Depends(get_db)):
    labs = lab_service.list_labs(db, q=q)
    return LabList(items=[_lab_out(lab) for lab in labs], total=len(labs))


@router.post("", response_model=LabOut, status_code=status.HTTP_201_CREATED)
def create_lab(payload: LabCreate, db: Session = Depends(get_db)):
    lab = Lab(**payload.model_dump())
    db.add(lab)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_NUMBER_MESSAGE) from exc

    db.refresh(lab)
    return _lab_out(lab)


@router.get("/{lab_id}", response_model=LabOut)
def get_lab(lab_id: int, db: Session = Depends(get_db)):
    return _lab_out(_get_lab(db, lab_id))


@router.patch("/{lab_id}", response_model=LabOut)
def update_lab(lab_id: int, payload: LabUpdate, db: Session = Depends(get_db)):
    lab = _get_lab(db, lab_id)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=400, detail="Нет полей для изменения")

    for field_name, value in data.items():
        setattr(lab, field_name, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_NUMBER_MESSAGE) from exc

    db.refresh(lab)
    return _lab_out(lab)


@router.delete("/{lab_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lab(
    lab_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(runtime_settings),
):
    lab = _get_lab(db, lab_id)
    db.delete(lab)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Нельзя удалить лабораторную работу: по ней уже есть попытки защиты",
        ) from exc

    rag.invalidate_lab_index(settings, lab.id)
    return None


@router.get("/{lab_id}/readiness", response_model=LabReadinessOut)
def get_lab_readiness(lab_id: int, db: Session = Depends(get_db)):
    lab = _get_lab(db, lab_id)
    chunk_count, question_count, issues = lab_readiness(db, lab)
    return LabReadinessOut(
        lab_id=lab.id,
        chunk_count=chunk_count,
        question_count=question_count,
        ready=not issues,
        issues=issues,
    )


@router.get("/{lab_id}/questions", response_model=QuestionList)
def list_lab_questions(lab_id: int, db: Session = Depends(get_db)):
    lab = _get_lab(db, lab_id)
    items = question_service.list_questions(db, lab.id)
    return QuestionList(
        items=[QuestionOut.model_validate(question) for question in items],
        total=len(items),
    )


@router.post(
    "/{lab_id}/questions",
    response_model=QuestionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_lab_question(
    lab_id: int,
    payload: QuestionCreate,
    db: Session = Depends(get_db),
):
    lab = _get_lab(db, lab_id)
    position = payload.position
    if position is None:
        position = question_service.next_position(db, lab.id)

    question = Question(
        lab_id=lab.id,
        text=payload.text,
        reference_answer=payload.reference_answer,
        criteria=payload.criteria,
        kind=QuestionKind.main,
        source=QuestionSource.teacher,
        position=position,
    )
    db.add(question)
    db.commit()
    db.refresh(question)
    return question


@router.post("/{lab_id}/questions/import", response_model=QuestionImportResult)
async def import_lab_questions(
    lab_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    lab = _get_lab(db, lab_id)
    if not file.filename:
        raise HTTPException(status_code=400, detail="Не указано имя файла")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Файл пуст")
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="Файл больше 10 МБ")

    try:
        imported, skipped, total = question_service.import_questions(
            db, lab, file.filename, content
        )
    except QuestionImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return QuestionImportResult(imported=imported, skipped=skipped, total=total)


@questions_router.patch("/{question_id}", response_model=QuestionOut)
def update_question(
    question_id: int,
    payload: QuestionUpdate,
    db: Session = Depends(get_db),
):
    question = _get_question(db, question_id)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=400, detail="Нет полей для изменения")

    for field_name, value in data.items():
        setattr(question, field_name, value)

    db.commit()
    db.refresh(question)
    return question


@questions_router.delete("/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: int, db: Session = Depends(get_db)):
    question = _get_question(db, question_id)
    db.delete(question)
    db.commit()
    return None
