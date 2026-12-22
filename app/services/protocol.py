from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Answer, Attempt, AttemptStatus

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    AttemptStatus.in_progress: "идёт",
    AttemptStatus.completed: "завершена",
    AttemptStatus.failed: "прервана",
}

_FONT_CACHE: str | None = None
_FONT_BOLD_CACHE: str | None = None

_NORMAL_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Verdana.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
_BOLD_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Verdana Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def protocol_paths(settings: Settings, attempt_id: int) -> tuple[Path, Path]:
    folder = settings.protocols_dir
    return folder / f"attempt_{attempt_id}.txt", folder / f"attempt_{attempt_id}.pdf"


def _relative(path: Path, settings: Settings) -> str:
    try:
        return str(path.relative_to(settings.base_dir))
    except ValueError:
        return str(path)


def _modified_before(path: Path, value: datetime) -> bool:
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    else:
        value = value.astimezone(UTC)
    return modified + timedelta(seconds=1) < value


def _fmt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y %H:%M:%S")


def _as_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _sections(session: Session, attempt: Attempt) -> list[tuple[str, str]]:
    student = attempt.student
    lab = attempt.lab
    answers = list(
        session.scalars(
            select(Answer)
            .where(Answer.attempt_id == attempt.id)
            .order_by(Answer.id)
        )
    )

    sections: list[tuple[str, str]] = [
        ("title", "ПРОТОКОЛ УСТНОЙ ЗАЩИТЫ ЛАБОРАТОРНОЙ РАБОТЫ"),
        ("divider", "=" * 70),
        ("meta", f"Студент: {student.full_name}"),
        ("meta", f"Группа: {student.group_name}"),
        ("meta", f"Лабораторная работа: №{lab.number} «{lab.title}»"),
        ("meta", f"Попытка: {attempt.attempt_number}"),
        ("meta", f"Начало: {_fmt(attempt.datetime_start)}"),
        ("meta", f"Окончание: {_fmt(attempt.datetime_end)}"),
        (
            "meta",
            f"Статус: {STATUS_LABELS.get(attempt.status, attempt.status.value)}",
        ),
        (
            "meta",
            "Итоговая оценка: "
            + (str(attempt.final_grade) if attempt.final_grade is not None else "—"),
        ),
        (
            "meta",
            "Изменено вручную: " + ("да" if attempt.manually_corrected else "нет"),
        ),
        (
            "meta",
            "Требует проверки: " + ("да" if attempt.needs_review else "нет"),
        ),
    ]

    state = attempt.state or {}
    correction = state.get("manual_correction") if isinstance(state, dict) else None
    if isinstance(correction, dict):
        sections.append(
            (
                "meta",
                "Ручная корректировка: "
                f"{correction.get('previous_grade')} → {correction.get('new_grade')} "
                f"({correction.get('at')})",
            )
        )

    sections.extend([("divider", "-" * 70), ("heading", "ДИАЛОГ")])

    main_index = 0
    for answer in answers:
        if answer.is_followup:
            label = "уточняющий вопрос"
        else:
            main_index += 1
            label = f"основной вопрос {main_index}"

        sections.append(
            (
                "question",
                f"[{_fmt(answer.asked_at)}] Преподаватель · {label}:\n"
                f"{answer.question_text}",
            )
        )
        sections.append(
            (
                "answer",
                f"[{_fmt(answer.timestamp)}] Студент:\n"
                + (answer.recognized_text or "Ответ не получен."),
            )
        )

        analysis = answer.analysis or {}
        if analysis:
            lines = [
                "Анализ: "
                + str(analysis.get("verdict") or "—")
                + f", score {float(analysis.get('score') or 0.0):.2f}"
            ]
            feedback = str(analysis.get("feedback") or "").strip()
            if feedback:
                lines.append("Комментарий: " + feedback)
            missing = _as_list(analysis.get("missing_points"))
            if missing:
                lines.append("Пробелы: " + ", ".join(missing))
            contradictions = _as_list(analysis.get("contradictions"))
            if contradictions:
                lines.append("Противоречия: " + ", ".join(contradictions))
            if answer.intermediate_grade is not None:
                lines.append(f"Оценка ответа: {answer.intermediate_grade}")
            sections.append(("analysis", "\n".join(lines)))

        sections.append(("divider", "-" * 70))

    sections.extend(
        [
            ("heading", "ОБОСНОВАНИЕ ИТОГОВОЙ ОЦЕНКИ"),
            ("body", attempt.justification or "Обоснование отсутствует."),
            ("divider", "=" * 70),
            ("heading", "АУДИО И ФАЙЛЫ"),
            (
                "body",
                "Итоговая аудиозапись (WAV): "
                + (attempt.audio_wav_path or "не сохранена"),
            ),
            (
                "body",
                "Итоговая аудиозапись (WebM/Opus): "
                + (attempt.audio_path or "не сохранена"),
            ),
        ]
    )

    return sections


def _register_pdf_fonts() -> tuple[str, str]:
    global _FONT_CACHE, _FONT_BOLD_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE, _FONT_BOLD_CACHE or _FONT_CACHE

    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        logger.warning("reportlab не установлен — PDF будет без кириллического шрифта")
        _FONT_CACHE = "Helvetica"
        _FONT_BOLD_CACHE = "Helvetica-Bold"
        return _FONT_CACHE, _FONT_BOLD_CACHE

    normal = "Helvetica"
    bold = "Helvetica-Bold"

    for candidate in _NORMAL_FONTS:
        path = Path(candidate)
        if not path.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("AssistantFont", str(path)))
            normal = "AssistantFont"
            break
        except Exception:
            continue

    for candidate in _BOLD_FONTS:
        path = Path(candidate)
        if not path.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("AssistantFont-Bold", str(path)))
            bold = "AssistantFont-Bold"
            break
        except Exception:
            continue

    if normal == "AssistantFont" and bold == "Helvetica-Bold":
        bold = normal

    try:
        pdfmetrics.registerFontFamily(
            "AssistantFont",
            normal=normal,
            bold=bold,
            italic=normal,
            boldItalic=bold,
        )
    except Exception:
        pass

    _FONT_CACHE = normal
    _FONT_BOLD_CACHE = bold
    return normal, bold


def _write_pdf(sections: list[tuple[str, str]], target: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    normal, bold = _register_pdf_fonts()

    styles = {
        "title": ParagraphStyle(
            "title", fontName=bold, fontSize=15, leading=19, spaceAfter=8
        ),
        "heading": ParagraphStyle(
            "heading", fontName=bold, fontSize=12, leading=15, spaceBefore=10, spaceAfter=6
        ),
        "meta": ParagraphStyle(
            "meta", fontName=normal, fontSize=9.5, leading=13, spaceAfter=1
        ),
        "question": ParagraphStyle(
            "question", fontName=bold, fontSize=10, leading=14, spaceBefore=6, spaceAfter=2
        ),
        "answer": ParagraphStyle(
            "answer", fontName=normal, fontSize=10, leading=14, spaceAfter=2
        ),
        "analysis": ParagraphStyle(
            "analysis", fontName=normal, fontSize=8.5, leading=11.5, textColor="#555555", spaceAfter=2
        ),
        "body": ParagraphStyle(
            "body", fontName=normal, fontSize=10, leading=14, spaceAfter=4
        ),
        "divider": ParagraphStyle(
            "divider", fontName=normal, fontSize=8, leading=10, textColor="#999999"
        ),
    }

    document = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Протокол устной защиты",
        author="ИИ-ассистент преподавателя",
    )

    flowables = []
    for kind, text in sections:
        style = styles.get(kind)
        if style is None:
            continue
        content = escape(text).replace("\n", "<br/>")
        flowables.append(Paragraph(content, style))
        if kind in {"title", "heading"}:
            flowables.append(Spacer(1, 2))

    document.build(flowables)


def generate_protocol(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> tuple[Path, Path | None]:
    settings.protocols_dir.mkdir(parents=True, exist_ok=True)
    txt_path, pdf_path = protocol_paths(settings, attempt.id)

    sections = _sections(session, attempt)
    txt_path.write_text(
        "\n".join(text for _, text in sections) + "\n",
        encoding="utf-8",
    )

    written_pdf: Path | None = None
    try:
        _write_pdf(sections, pdf_path)
        written_pdf = pdf_path
    except Exception:
        logger.exception("Не удалось сформировать PDF-протокол попытки %s", attempt.id)
        pdf_path.unlink(missing_ok=True)

    attempt.protocol_path = _relative(txt_path, settings)
    return txt_path, written_pdf


def ensure_protocol(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> tuple[Path, Path | None]:
    txt_path, pdf_path = protocol_paths(settings, attempt.id)
    stale = False
    if txt_path.exists():
        stale = _modified_before(txt_path, attempt.updated_at)
    elif pdf_path.exists():
        stale = _modified_before(pdf_path, attempt.updated_at)

    if txt_path.exists() and pdf_path.exists() and not stale:
        attempt.protocol_path = _relative(txt_path, settings)
        return txt_path, pdf_path
    return generate_protocol(session, settings, attempt)


def reset_protocol(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> None:
    txt_path, pdf_path = protocol_paths(settings, attempt.id)
    txt_path.unlink(missing_ok=True)
    pdf_path.unlink(missing_ok=True)
    attempt.protocol_path = None
    generate_protocol(session, settings, attempt)
