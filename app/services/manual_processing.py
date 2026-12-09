from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.services.text_io import TextDecodeError, decode_text

MAX_CHUNK_CHARS = 1200
MIN_TAIL_CHARS = 200

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WHITESPACE = re.compile(r"\s+")


class ManualProcessingError(Exception):
    pass


@dataclass(frozen=True)
class TextBlock:
    text: str
    page: int | None = None
    heading_level: int = 0


@dataclass
class ChunkDraft:
    text: str
    page: int | None = None
    section: str | None = None
    heading: str | None = None


def _normalize(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u00ad", "")
    return _WHITESPACE.sub(" ", text).strip()


def _join_lines(lines: list[str]) -> str:
    result = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if not result:
            result = line
        elif result.endswith("-") and line[:1].islower():
            result = result[:-1] + line
        else:
            result = f"{result} {line}"
    return _normalize(result)


def _heuristic_heading_level(line: str) -> int:
    text = line.strip()
    if not text or len(text) > 120:
        return 0
    if text[-1] in ".?!;:,":
        return 0

    letters = [char for char in text if char.isalpha()]
    if len(letters) >= 3 and all(char.isupper() for char in letters):
        return 1

    numbered = re.match(r"^(\d+(?:\.\d+)*)\.?\s+\S", text)
    if numbered:
        return min(numbered.group(1).count(".") + 1, 3)

    lowered = text.casefold()
    if re.match(r"^(глава|раздел|часть)\b", lowered):
        return 1
    if re.match(r"^(тема|лабораторная\s+работа)\b", lowered):
        return 1
    return 0


def _docx_heading_level(style_name: str) -> int:
    name = (style_name or "").strip().lower()
    if name in {"title", "заголовок", "название"}:
        return 1
    match = re.search(r"(?:heading|заголовок)\s*(\d+)", name)
    if match:
        return min(int(match.group(1)), 3)
    return 0


def _blocks_from_text(text: str, page: int | None = None) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    buffer: list[str] = []

    def flush() -> None:
        if not buffer:
            return
        joined = _join_lines(buffer)
        buffer.clear()
        if joined:
            blocks.append(TextBlock(joined, page=page))

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue

        level = _heuristic_heading_level(line)
        if level:
            flush()
            blocks.append(TextBlock(_normalize(line), page=page, heading_level=level))
        else:
            buffer.append(line)

    flush()
    return blocks


def _extract_pdf(content: bytes) -> list[TextBlock]:
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:
        raise ManualProcessingError("Не удалось открыть PDF: файл повреждён") from exc

    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception as exc:
            raise ManualProcessingError("PDF защищён паролем") from exc
        if not unlocked:
            raise ManualProcessingError("PDF защищён паролем")

    blocks: list[TextBlock] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        blocks.extend(_blocks_from_text(text, page=number))

    if not blocks:
        raise ManualProcessingError(
            "В PDF не найден текст. Возможно, документ является сканом."
        )
    return blocks


def _extract_docx(content: bytes) -> list[TextBlock]:
    try:
        document = Document(io.BytesIO(content))
    except Exception as exc:
        raise ManualProcessingError("Не удалось открыть DOCX: файл повреждён") from exc

    blocks: list[TextBlock] = []
    for paragraph in document.paragraphs:
        text = _normalize(paragraph.text)
        if not text:
            continue

        style_name = paragraph.style.name if paragraph.style is not None else ""
        level = _docx_heading_level(style_name) or _heuristic_heading_level(text)
        blocks.append(TextBlock(text, heading_level=level))

    for table in document.tables:
        for row in table.rows:
            cells = [_normalize(cell.text) for cell in row.cells]
            line = " | ".join(cell for cell in cells if cell)
            if line:
                blocks.append(TextBlock(line))

    if not blocks:
        raise ManualProcessingError("В DOCX не найден текст")
    return blocks


def _extract_txt(content: bytes) -> list[TextBlock]:
    try:
        text = decode_text(content)
    except TextDecodeError as exc:
        raise ManualProcessingError(str(exc)) from exc

    blocks = _blocks_from_text(text)
    if not blocks:
        raise ManualProcessingError("В TXT не найден текст")
    return blocks


def extract_blocks(filename: str, content: bytes) -> list[TextBlock]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(content)
    if suffix == ".docx":
        return _extract_docx(content)
    if suffix == ".txt":
        return _extract_txt(content)
    raise ManualProcessingError("Поддерживаются файлы PDF, DOCX и TXT")


def _split_long(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    pieces: list[str] = []
    current = ""

    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue

        while len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:max_chars])
            sentence = sentence[max_chars:].lstrip()
            if not sentence:
                break
        if not sentence:
            continue

        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = sentence if not current else f"{current} {sentence}"

    if current:
        pieces.append(current)
    return [piece for piece in pieces if piece]


def build_chunks(
    blocks: list[TextBlock],
    max_chars: int = MAX_CHUNK_CHARS,
) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    buffer: list[str] = []
    buffer_len = 0
    first_page: int | None = None
    section: str | None = None
    heading: str | None = None

    def flush() -> None:
        nonlocal buffer, buffer_len, first_page
        if not buffer:
            return
        text = "\n\n".join(buffer).strip()
        if text:
            chunks.append(ChunkDraft(text, first_page, section, heading))
        buffer = []
        buffer_len = 0
        first_page = None

    for block in blocks:
        if block.heading_level:
            flush()
            if block.heading_level <= 1:
                section = block.text
            heading = block.text
            continue

        for piece in _split_long(block.text, max_chars):
            if buffer and buffer_len + len(piece) + 2 > max_chars:
                flush()
            if not buffer:
                first_page = block.page
            buffer.append(piece)
            buffer_len += len(piece) + 2
            if buffer_len >= max_chars:
                flush()

    flush()

    if (
        len(chunks) >= 2
        and len(chunks[-1].text) < MIN_TAIL_CHARS
        and chunks[-1].section == chunks[-2].section
        and chunks[-1].heading == chunks[-2].heading
    ):
        tail = chunks[-1]
        previous = chunks[-2]
        if len(previous.text) + len(tail.text) + 2 <= max_chars:
            previous.text = previous.text + "\n\n" + tail.text
            chunks.pop()

    return chunks
