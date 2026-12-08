from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import Student
from app.schemas.student import (
    GroupList,
    ImportResult,
    ImportRowError,
    StudentCreate,
    StudentList,
    StudentOut,
    StudentUpdate,
)
from app.services import students as student_service
from app.services.student_io import (
    MAX_FILE_SIZE,
    StudentImportError,
    export_csv,
    export_xlsx,
    import_students,
)

router = APIRouter(prefix="/api/students", tags=["students"])

DUPLICATE_MESSAGE = "Студент с такими ФИО и группой уже существует"


def _get_student(db: Session, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Студент не найден")
    return student


@router.get("", response_model=StudentList)
def list_students(
    q: str = "",
    group: str = "",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = student_service.list_students(
        db, q=q, group=group, limit=limit, offset=offset
    )
    return StudentList(
        items=[StudentOut.model_validate(student) for student in items],
        total=total,
    )


@router.get("/groups", response_model=GroupList)
def list_groups(db: Session = Depends(get_db)):
    return GroupList(items=student_service.list_groups(db))


@router.get("/export")
def export_students(
    format: Literal["csv", "xlsx"] = "csv",
    q: str = "",
    group: str = "",
    db: Session = Depends(get_db),
):
    items = student_service.filtered_students(db, q=q, group=group)
    stamp = date.today().isoformat()

    if format == "xlsx":
        content = export_xlsx(items)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"students_{stamp}.xlsx"
    else:
        content = export_csv(items)
        media_type = "text/csv; charset=utf-8"
        filename = f"students_{stamp}.csv"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import", response_model=ImportResult)
async def import_students_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Не указано имя файла")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Файл пуст")
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="Файл больше 10 МБ")

    try:
        outcome = import_students(db, file.filename, content)
    except StudentImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ImportResult(
        imported=outcome.imported,
        skipped=outcome.skipped,
        total=outcome.total,
        errors=[
            ImportRowError(row=problem.row, message=problem.message)
            for problem in outcome.errors
        ],
    )


@router.post("", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)):
    student = Student(**payload.model_dump())
    db.add(student)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_MESSAGE) from exc

    db.refresh(student)
    return student


@router.get("/{student_id}", response_model=StudentOut)
def get_student(student_id: int, db: Session = Depends(get_db)):
    return _get_student(db, student_id)


@router.patch("/{student_id}", response_model=StudentOut)
def update_student(student_id: int, payload: StudentUpdate, db: Session = Depends(get_db)):
    student = _get_student(db, student_id)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=400, detail="Нет полей для изменения")

    for field_name, value in data.items():
        setattr(student, field_name, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_MESSAGE) from exc

    db.refresh(student)
    return student


@router.delete("/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_student(student_id: int, db: Session = Depends(get_db)):
    student = _get_student(db, student_id)
    db.delete(student)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Нельзя удалить студента: по нему уже есть попытки защиты",
        ) from exc
    return None
