from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Student
from app.services.text_io import (
    MAX_UPLOAD_SIZE,
    TextDecodeError,
    read_csv_rows,
)

MAX_FILE_SIZE = MAX_UPLOAD_SIZE
MAX_ROWS = 10_000

EXPORT_HEADERS = ("Фамилия", "Имя", "Отчество", "Группа")
FIELD_LABELS = {
    "last_name": "Фамилия",
    "first_name": "Имя",
    "middle_name": "Отчество",
    "group_name": "Группа",
}
MAX_LENGTHS = {"last_name": 100, "first_name": 100, "middle_name": 100, "group_name": 50}
REQUIRED_FIELDS = ("last_name", "first_name", "middle_name", "group_name")

HEADER_ALIASES = {
    "last_name": ("фамилия", "фамилиястудента", "lastname", "surname", "last"),
    "first_name": ("имя", "имястудента", "firstname", "name", "first"),
    "middle_name": (
        "отчество",
        "отчествостудента",
        "middlename",
        "patronymic",
        "patronym",
    ),
    "group_name": ("группа", "учебнаягруппа", "группастудента", "group", "groupname"),
}


def _normalize_header(value: object) -> str:
    text = "" if value is None else str(value)
    return re.sub(r"[\s_\-]+", "", text.strip().lower())


ALIAS_TO_FIELD = {
    _normalize_header(alias): field_name
    for field_name, aliases in HEADER_ALIASES.items()
    for alias in aliases
}


class StudentImportError(Exception):
    pass


@dataclass(frozen=True)
class RowProblem:
    row: int
    message: str


@dataclass(frozen=True)
class ImportOutcome:
    imported: int
    skipped: int
    total: int
    errors: list[RowProblem]


def _cell_to_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("\u00a0", " ").strip()


def _read_csv(content: bytes) -> list[list[object]]:
    try:
        rows = read_csv_rows(content)
    except TextDecodeError as exc:
        raise StudentImportError(str(exc)) from exc

    if not rows:
        raise StudentImportError("Файл пуст")
    if len(rows) > MAX_ROWS + 1:
        raise StudentImportError(f"Слишком много строк: максимум {MAX_ROWS}")
    return [list(row) for row in rows]


def _read_xlsx(content: bytes) -> list[list[object]]:
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise StudentImportError("Не удалось прочитать XLSX: файл повреждён") from exc

    try:
        sheet = workbook.active
        if sheet is None:
            raise StudentImportError("В файле нет активного листа")

        rows: list[list[object]] = []
        for row in sheet.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_ROWS + 1:
                raise StudentImportError(f"Слишком много строк: максимум {MAX_ROWS}")
        return rows
    finally:
        workbook.close()


def _parse_table(rows: list[list[object]]) -> tuple[list[tuple[int, dict[str, str]]], list[RowProblem], int]:
    header_index = 0
    while header_index < len(rows) and not any(_cell_to_str(cell) for cell in rows[header_index]):
        header_index += 1
    if header_index >= len(rows):
        raise StudentImportError("Файл не содержит данных")

    field_index: dict[str, int] = {}
    for index, header in enumerate(rows[header_index]):
        field_name = ALIAS_TO_FIELD.get(_normalize_header(header))
        if field_name is not None and field_name not in field_index:
            field_index[field_name] = index

    missing = [FIELD_LABELS[field] for field in REQUIRED_FIELDS if field not in field_index]
    if missing:
        raise StudentImportError(
            "Не найдены обязательные колонки: "
            + ", ".join(missing)
            + ". Ожидаются заголовки: Фамилия, Имя, Отчество, Группа."
        )

    valid_rows: list[tuple[int, dict[str, str]]] = []
    problems: list[RowProblem] = []
    total = 0

    for row_number, raw in enumerate(rows[header_index + 1 :], start=header_index + 2):
        values = {
            field: _cell_to_str(raw[index]) if index < len(raw) else ""
            for field, index in field_index.items()
        }
        if not any(values.values()):
            continue

        total += 1
        issues: list[str] = []
        for field in REQUIRED_FIELDS:
            value = values[field]
            if not value:
                issues.append(f"не заполнено поле «{FIELD_LABELS[field]}»")
            elif len(value) > MAX_LENGTHS[field]:
                issues.append(
                    f"«{FIELD_LABELS[field]}» длиннее {MAX_LENGTHS[field]} символов"
                )

        if issues:
            problems.append(RowProblem(row_number, "; ".join(issues)))
        else:
            valid_rows.append((row_number, values))

    return valid_rows, problems, total


def import_students(session: Session, filename: str, content: bytes) -> ImportOutcome:
    if len(content) > MAX_FILE_SIZE:
        raise StudentImportError("Файл больше 10 МБ")

    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        rows = _read_csv(content)
    elif suffix == ".xlsx":
        rows = _read_xlsx(content)
    elif suffix == ".xls":
        raise StudentImportError("Формат .xls не поддерживается. Сохраните файл как .xlsx")
    else:
        raise StudentImportError("Поддерживаются только файлы CSV и XLSX")

    valid_rows, problems, total = _parse_table(rows)

    existing = {
        (
            student.last_name.casefold(),
            student.first_name.casefold(),
            student.middle_name.casefold(),
            student.group_name.casefold(),
        )
        for student in session.scalars(select(Student))
    }

    seen: set[tuple[str, ...]] = set()
    to_add: list[Student] = []
    for row_number, values in valid_rows:
        key = tuple(values[field].casefold() for field in REQUIRED_FIELDS)
        if key in seen:
            problems.append(RowProblem(row_number, "дубликат внутри файла"))
            continue
        seen.add(key)
        if key in existing:
            problems.append(
                RowProblem(row_number, "студент с такими ФИО и группой уже есть в списке")
            )
            continue
        to_add.append(Student(**values))

    if to_add:
        session.add_all(to_add)
        try:
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            raise StudentImportError("Не удалось сохранить студентов") from exc

    problems.sort(key=lambda problem: problem.row)
    return ImportOutcome(
        imported=len(to_add),
        skipped=len(problems),
        total=total,
        errors=problems,
    )


def export_csv(students: list[Student]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(EXPORT_HEADERS)
    for student in students:
        writer.writerow(
            [student.last_name, student.first_name, student.middle_name, student.group_name]
        )
    return buffer.getvalue().encode("utf-8-sig")


def export_xlsx(students: list[Student]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Студенты"
    sheet.append(list(EXPORT_HEADERS))
    for student in students:
        sheet.append(
            [student.last_name, student.first_name, student.middle_name, student.group_name]
        )

    for index, width in enumerate((24, 20, 24, 16), start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()
