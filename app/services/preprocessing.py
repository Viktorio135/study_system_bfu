from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Lab,
    Manual,
    ManualChunk,
    Question,
    QuestionKind,
    QuestionSource,
    lab_manuals,
)
from app.providers.deterministic import synthesize_questions
from app.providers.llm import (
    LLMError,
    LLMProvider,
    LLMRequest,
    create_llm_provider,
)
from app.schemas.preprocessing import GeneratedQuestion, GeneratedQuestionList
from app.services.questions import next_position

logger = logging.getLogger(__name__)

MAX_CONTEXT_CHARS = 12_000
MAX_CONTEXT_CHUNKS = 40
MAX_CONTEXT_SCAN = 200
EXTERNAL_PROVIDERS = {"external", "openai"}

_LOW_VALUE = re.compile(
    r"(оглавление|содержание|список\s+литературы|библиограф|references)",
    re.IGNORECASE,
)
_DEFINITION_MARKERS = re.compile(
    r"(—\s*это|означает|определяется\s+как|называется|"
    r"представляет\s+собой|понимается\s+как)",
    re.IGNORECASE,
)


class PreprocessError(Exception):
    pass


@dataclass
class PreprocessOutcome:
    target: int
    generated: int
    total_questions: int
    provider: str
    model: str
    fallback_used: bool
    warning: str | None


def _count_main_questions(
    session: Session,
    lab_id: int,
    source: QuestionSource | None = None,
) -> int:
    stmt = select(func.count(Question.id)).where(
        Question.lab_id == lab_id,
        Question.kind == QuestionKind.main,
        Question.is_active.is_(True),
    )
    if source is not None:
        stmt = stmt.where(Question.source == source)
    return session.scalar(stmt) or 0


def _is_informative(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 80:
        return False
    if _LOW_VALUE.search(stripped[:250]):
        return False

    dots = stripped.count(".")
    if dots >= 15 and dots / max(len(stripped), 1) > 0.04:
        return False

    digits = sum(char.isdigit() for char in stripped)
    if digits / max(len(stripped), 1) > 0.35:
        return False

    letters = sum(char.isalpha() for char in stripped)
    return letters >= 50


def _chunk_priority(chunk: ManualChunk) -> int:
    score = 0
    if _DEFINITION_MARKERS.search(chunk.text):
        score += 5
    if chunk.heading or chunk.section:
        score += 3
    if 200 <= len(chunk.text) <= 1500:
        score += 1
    return score


def _lab_context(session: Session, lab_id: int) -> tuple[str, bool]:
    stmt = (
        select(ManualChunk, Manual)
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab_id)
        .order_by(ManualChunk.manual_id, ManualChunk.chunk_index)
        .limit(MAX_CONTEXT_SCAN)
    )
    rows = session.execute(stmt).all()
    if not rows:
        return "", False

    informative = [
        (chunk, manual)
        for chunk, manual in rows
        if _is_informative(chunk.text)
    ]
    if not informative:
        informative = rows[:MAX_CONTEXT_CHUNKS]

    ranked = sorted(
        informative,
        key=lambda item: _chunk_priority(item[0]),
        reverse=True,
    )

    selected: list[tuple[ManualChunk, Manual]] = []
    total = 0
    for chunk, manual in ranked:
        if len(selected) >= MAX_CONTEXT_CHUNKS:
            break
        if selected and total + len(chunk.text) > MAX_CONTEXT_CHARS:
            break
        selected.append((chunk, manual))
        total += len(chunk.text)

    selected.sort(key=lambda item: (item[1].id, item[0].chunk_index))

    has_local_only = any(manual.local_only for _, manual in selected)
    parts: list[str] = []
    for chunk, manual in selected:
        prefix = " / ".join(
            part
            for part in (manual.title, chunk.section, chunk.heading)
            if part
        )
        block = f"[{prefix}] {chunk.text}" if prefix else chunk.text
        parts.append(block)

    return "\n\n".join(parts), has_local_only


def _load_system_prompt(settings: Settings) -> str:
    path = (
        settings.base_dir
        / "prompts"
        / settings.prompt_version
        / "generate_questions.md"
    )
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PreprocessError(
            f"Не найден системный промпт: {path.relative_to(settings.base_dir)}"
        ) from exc


def _build_user_prompt(context: str, count: int, lab_title: str) -> str:
    return (
        f"Тема лабораторной работы: {lab_title}\n"
        f"Сгенерируй {count} основных теоретических вопроса.\n"
        "Вопросы должны проверять ключевые термины, определения, свойства и "
        "причинно-следственные связи из материалов.\n"
        "Не цитируй произвольные предложения целиком и не спрашивай об "
        "оформлении, титульных листах, оглавлении или персональных данных.\n"
        "Каждый вопрос должен содержать проверяемое понятие или термин.\n"
        "Каждый вопрос должен иметь эталонный ответ и критерии оценивания.\n"
        "Не повторяй вопросы и не добавляй пояснений вне JSON.\n\n"
        f"МАТЕРИАЛЫ:\n{context}"
    )


def _resolve_provider(
    settings: Settings,
    has_local_only: bool,
) -> LLMProvider:
    provider_name = settings.llm_provider.strip().lower()

    if provider_name in EXTERNAL_PROVIDERS:
        if not settings.allow_external_llm:
            raise PreprocessError(
                "Внешние LLM отключены. Включайте их только для предобработки "
                "через ASSISTANT_ALLOW_EXTERNAL_LLM=true."
            )
        if has_local_only:
            raise PreprocessError(
                "Материалы помечены как локальные: внешняя LLM запрещена."
            )

    try:
        return create_llm_provider(settings)
    except LLMError as exc:
        raise PreprocessError(str(exc)) from exc


def _generate_questions(
    provider: LLMProvider,
    settings: Settings,
    system_prompt: str,
    user_prompt: str,
    count: int,
    context: str,
) -> tuple[list[GeneratedQuestion], bool, str | None]:
    request_user = user_prompt
    last_error = "неизвестная ошибка"

    for attempt in range(settings.llm_max_retries + 1):
        try:
            raw = provider.complete(
                LLMRequest(
                    system=system_prompt,
                    user=request_user,
                    task="questions",
                    count=count,
                    context=context,
                )
            )
            parsed = GeneratedQuestionList.model_validate_json(raw)
            return parsed.questions, False, None
        except (ValidationError, ValueError) as exc:
            last_error = str(exc)[:500]
            logger.warning(
                "Невалидный ответ LLM (попытка %s/%s): %s",
                attempt + 1,
                settings.llm_max_retries + 1,
                last_error,
            )
            request_user = (
                user_prompt
                + "\n\nПредыдущий ответ не прошёл валидацию: "
                + last_error
                + "\nВерни только корректный JSON по заданной схеме."
            )
        except LLMError as exc:
            last_error = str(exc)[:500]
            logger.warning("Ошибка LLM: %s", last_error)
            break

    fallback = GeneratedQuestionList.model_validate(
        synthesize_questions(context, count)
    )
    warning = (
        "LLM недоступна или вернула невалидный ответ "
        f"({last_error}). Сгенерированы детерминированные вопросы."
    )
    return fallback.questions, True, warning


def preprocess_lab(
    session: Session,
    settings: Settings,
    lab: Lab,
    force: bool = False,
    provider: LLMProvider | None = None,
) -> PreprocessOutcome:
    target = lab.main_questions_count

    if force:
        session.execute(
            delete(Question).where(
                Question.lab_id == lab.id,
                Question.kind == QuestionKind.main,
                Question.source == QuestionSource.llm,
            )
        )
        session.commit()

    total = _count_main_questions(session, lab.id)
    deficit = max(0, target - total)

    if deficit == 0:
        current_provider = provider
        return PreprocessOutcome(
            target=target,
            generated=0,
            total_questions=total,
            provider=current_provider.name if current_provider else settings.llm_provider,
            model=current_provider.model if current_provider else settings.llm_model,
            fallback_used=False,
            warning=None,
        )

    context, has_local_only = _lab_context(session, lab.id)
    if not context.strip():
        raise PreprocessError(
            "Нет материалов для генерации: загрузите методички и привяжите их "
            "к лабораторной работе."
        )

    provider = provider or _resolve_provider(settings, has_local_only)
    if provider.name == "ollama":
        from app.services.ollama_bootstrap import start_background

        start_background(settings)
    system_prompt = _load_system_prompt(settings)
    user_prompt = _build_user_prompt(context, deficit, lab.title)

    generated, fallback_used, warning = _generate_questions(
        provider,
        settings,
        system_prompt,
        user_prompt,
        deficit,
        context,
    )

    existing_texts = {
        text.casefold()
        for text in session.scalars(
            select(Question.text).where(
                Question.lab_id == lab.id,
                Question.kind == QuestionKind.main,
            )
        )
    }

    position = next_position(session, lab.id)
    added = 0
    for item in generated:
        key = item.text.strip().casefold()
        if key in existing_texts:
            continue

        session.add(
            Question(
                lab_id=lab.id,
                text=item.text,
                reference_answer=item.reference_answer,
                criteria=item.criteria.model_dump(),
                kind=QuestionKind.main,
                source=QuestionSource.llm,
                position=position,
            )
        )
        position += 1
        added += 1
        existing_texts.add(key)

        if added >= deficit:
            break

    if added == 0 and warning is None:
        warning = "Все сгенерированные вопросы уже присутствуют в списке."
    elif added < deficit and warning is None:
        warning = (
            f"Сгенерировано меньше вопросов, чем требуется: {added} из {deficit}."
        )

    session.commit()
    total = _count_main_questions(session, lab.id)

    return PreprocessOutcome(
        target=target,
        generated=added,
        total_questions=total,
        provider=provider.name,
        model=provider.model,
        fallback_used=fallback_used,
        warning=warning,
    )
