from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.services.text_io import (
    MAX_UPLOAD_SIZE,
    TextDecodeError,
    decode_text,
    read_csv_rows,
)

MAX_QUESTION_LENGTH = 2000
MAX_ANSWER_LENGTH = 5000

QUESTION_HEADERS = {
    "вопрос",
    "вопросы",
    "текствопроса",
    "question",
    "questiontext",
    "text",
}
ANSWER_HEADERS = {
    "ответ",
    "эталон",
    "эталонныйответ",
    "эталонный",
    "answer",
    "reference",
    "referenceanswer",
}

_NUMBERING = re.compile(r"^\s*(?:\d+\s*[.)]\s*|[-–—•]\s*)")
_SPACES = re.compile(r"\s+")


class QuestionImportError(Exception):
    pass


@dataclass(frozen=True)
class ParsedQuestion:
    text: str
    reference_answer: str | None = None


def _clean(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\u00a0", " ").strip()
    text = _NUMBERING.sub("", text).strip()
    return _SPACES.sub(" ", text)


def _normalize_header(value: object) -> str:
    return re.sub(r"[\s_\-]+", "", str(value).strip().lower())


def _parse_txt(text: str) -> list[ParsedQuestion]:
    parsed: list[ParsedQuestion] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        cleaned = _clean(line)
        if not cleaned:
            continue
        if len(cleaned) > MAX_QUESTION_LENGTH:
            raise QuestionImportError(
                f"Строка {line_number}: вопрос длиннее {MAX_QUESTION_LENGTH} символов"
            )
        parsed.append(ParsedQuestion(cleaned))
    return parsed


def _parse_csv(content: bytes) -> list[ParsedQuestion]:
    rows = read_csv_rows(content)
    if not rows:
        return []

    header = [_normalize_header(cell) for cell in rows[0]]
    question_index = next(
        (index for index, cell in enumerate(header) if cell in QUESTION_HEADERS),
        None,
    )
    answer_index = next(
        (index for index, cell in enumerate(header) if cell in ANSWER_HEADERS),
        None,
    )
    start = 1 if question_index is not None else 0
    if question_index is None:
        question_index = 0

    parsed: list[ParsedQuestion] = []
    for line_number, row in enumerate(rows[start:], start=start + 1):
        if question_index >= len(row):
            continue

        text = _clean(row[question_index])
        if not text:
            continue
        if len(text) > MAX_QUESTION_LENGTH:
            raise QuestionImportError(
                f"Строка {line_number}: вопрос длиннее {MAX_QUESTION_LENGTH} символов"
            )

        answer: str | None = None
        if answer_index is not None and answer_index < len(row):
            answer = _clean(row[answer_index]) or None
            if answer is not None and len(answer) > MAX_ANSWER_LENGTH:
                raise QuestionImportError(
                    f"Строка {line_number}: ответ длиннее {MAX_ANSWER_LENGTH} символов"
                )

        parsed.append(ParsedQuestion(text, answer))
    return parsed


def parse_questions(filename: str, content: bytes) -> list[ParsedQuestion]:
    if len(content) > MAX_UPLOAD_SIZE:
        raise QuestionImportError("Файл больше 10 МБ")

    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".txt":
            text = decode_text(content)
            if not text.strip():
                raise QuestionImportError("Файл пуст")
            parsed = _parse_txt(text)
        elif suffix == ".csv":
            parsed = _parse_csv(content)
        else:
            raise QuestionImportError("Поддерживаются файлы TXT и CSV")
    except TextDecodeError as exc:
        raise QuestionImportError(str(exc)) from exc

    if not parsed:
        raise QuestionImportError("Не найдено ни одного вопроса")
    return parsed
