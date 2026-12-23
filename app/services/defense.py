from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    Answer,
    Attempt,
    AttemptStatus,
    Lab,
    Manual,
    ManualChunk,
    Question,
    QuestionKind,
    QuestionSource,
    Student,
    lab_manuals,
    utcnow,
)
from app.providers.deterministic import synthesize_answer_analysis
from app.providers.embeddings import EmbeddingError
from app.providers.llm import (
    LLMError,
    LLMProvider,
    LLMRequest,
    create_llm_provider,
)
from app.schemas.defense import AnswerAnalysis
from app.services import answer_prefetch, audio_store, protocol, rag
from app.services.audio_store import AnswerAudio
from app.services.grading import compute_final_grade, question_score, score_to_grade
from app.services.prompts import load_prompt

logger = logging.getLogger(__name__)

REVIEW_CONFIDENCE = 0.5


class DefenseError(Exception):
    pass


@dataclass
class DefensePrompt:
    attempt_id: int
    attempt_number: int
    question_index: int
    total_questions: int
    stage: str
    text: str
    followup_number: int
    max_followups: int
    assistant_stem_cluster: str | None = None
    assistant_audio_url: str | None = None


@dataclass
class DefenseState:
    attempt_id: int
    attempt_number: int
    question_index: int
    total_questions: int
    finished: bool
    prompt: DefensePrompt | None
    final_grade: int | None
    justification: str | None


def _load_state(attempt: Attempt) -> dict:
    return dict(attempt.state or {})


def _save_state(attempt: Attempt, state: dict) -> None:
    attempt.state = state


def _chunk_count(session: Session, lab_id: int) -> int:
    return (
        session.scalar(
            select(func.count(ManualChunk.id))
            .join(Manual, ManualChunk.manual_id == Manual.id)
            .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
            .where(lab_manuals.c.lab_id == lab_id)
        )
        or 0
    )


def _select_questions(
    session: Session,
    settings: Settings,
    student_id: int,
    lab: Lab,
) -> list[Question]:
    def load_questions() -> list[Question]:
        return list(
            session.scalars(
                select(Question)
                .where(
                    Question.lab_id == lab.id,
                    Question.kind == QuestionKind.main,
                    Question.is_active.is_(True),
                )
                .order_by(Question.position.is_(None), Question.position, Question.id)
            )
        )

    questions = load_questions()
    generation_error: str | None = None

    if not questions or len(questions) < lab.main_questions_count:
        if _chunk_count(session, lab.id) > 0:
            from app.services.preprocessing import (
                PreprocessError,
                preprocess_lab,
            )

            try:
                outcome = preprocess_lab(session, settings, lab)
            except PreprocessError as exc:
                generation_error = str(exc)
                logger.warning("Автогенерация вопросов не удалась: %s", exc)
            else:
                if outcome.generated:
                    questions = load_questions()

    if not questions:
        if generation_error:
            raise DefenseError(
                "Не удалось автоматически сформировать вопросы: "
                f"{generation_error}"
            )
        raise DefenseError("Для лабораторной не подготовлены вопросы.")

    used_ids = set(
        session.scalars(
            select(Answer.question_id)
            .join(Attempt, Answer.attempt_id == Attempt.id)
            .where(
                Attempt.student_id == student_id,
                Attempt.lab_id == lab.id,
                Answer.question_id.is_not(None),
            )
        )
    )

    def order(items: list[Question]) -> list[Question]:
        unused = [question for question in items if question.id not in used_ids]
        used = [question for question in items if question.id in used_ids]
        return unused + used

    teacher = [question for question in questions if question.source == QuestionSource.teacher]
    generated = [question for question in questions if question.source == QuestionSource.llm]
    ordered = order(teacher) + order(generated)

    selected = ordered[: lab.main_questions_count]

    if len(selected) < lab.main_questions_count:
        raise DefenseError(
            "Недостаточно вопросов: нужно "
            f"{lab.main_questions_count}, доступно {len(selected)}. "
            "Запустите предобработку или добавьте вопросы."
        )
    return selected


def _next_attempt_number(session: Session, student_id: int, lab_id: int) -> int:
    last = session.scalar(
        select(func.max(Attempt.attempt_number)).where(
            Attempt.student_id == student_id,
            Attempt.lab_id == lab_id,
        )
    )
    return (last or 0) + 1


def _build_prompt(
    attempt: Attempt,
    state: dict,
    pending: Answer,
) -> DefensePrompt:
    stage = "followup" if pending.is_followup else "question"
    followup_number = int(state.get("followups_asked", 0)) if pending.is_followup else 0

    cluster = state.get("assistant_stem_cluster")
    return DefensePrompt(
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        question_index=int(state.get("current_index", 0)),
        total_questions=len(state.get("question_ids", [])),
        stage=stage,
        text=pending.question_text,
        followup_number=followup_number,
        max_followups=attempt.lab.max_followups,
        assistant_stem_cluster=cluster,
        assistant_audio_url=(
            f"/api/defense/{attempt.id}/assistant-audio/{cluster}"
            if cluster
            else None
        ),
    )


def _build_state(session: Session, attempt: Attempt) -> DefenseState:
    state = _load_state(attempt)
    total = len(state.get("question_ids", []))
    index = int(state.get("current_index", 0))

    if attempt.status == AttemptStatus.completed:
        return DefenseState(
            attempt_id=attempt.id,
            attempt_number=attempt.attempt_number,
            question_index=total,
            total_questions=total,
            finished=True,
            prompt=None,
            final_grade=attempt.final_grade,
            justification=attempt.justification,
        )

    if attempt.status == AttemptStatus.failed:
        return DefenseState(
            attempt_id=attempt.id,
            attempt_number=attempt.attempt_number,
            question_index=index,
            total_questions=total,
            finished=True,
            prompt=None,
            final_grade=attempt.final_grade,
            justification=attempt.justification or "Попытка прервана.",
        )

    pending_id = state.get("pending_answer_id")
    pending = session.get(Answer, pending_id) if pending_id else None
    if pending is None:
        raise DefenseError("Состояние попытки повреждено: нет текущего вопроса.")

    return DefenseState(
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        question_index=index,
        total_questions=total,
        finished=False,
        prompt=_build_prompt(attempt, state, pending),
        final_grade=None,
        justification=None,
    )


def _persist_assistant_speech(
    settings: Settings,
    attempt: Attempt,
    cluster: str,
    text: str,
) -> str | None:
    from app.providers.tts import TTSError, synthesize_speech

    try:
        wav_bytes = synthesize_speech(text, settings)
    except TTSError as exc:
        logger.warning("Не удалось синтезировать реплику ассистента: %s", exc)
        return None

    if not wav_bytes:
        return None
    try:
        audio_store.save_attempt_stem_audio(
            settings,
            attempt.id,
            cluster,
            wav_bytes,
        )
    except Exception:
        logger.exception("Не удалось сохранить реплику ассистента")
        return None
    return wav_bytes


def _new_answer(
    attempt: Attempt,
    question_text: str,
    *,
    question_id: int | None,
    parent_answer_id: int | None = None,
) -> Answer:
    return Answer(
        attempt_id=attempt.id,
        question_id=question_id,
        parent_answer_id=parent_answer_id,
        question_text=question_text,
        is_followup=parent_answer_id is not None,
        asked_at=utcnow(),
    )


def start_attempt(
    session: Session,
    settings: Settings,
    student: Student,
    lab: Lab,
    intro_audio: AnswerAudio | None = None,
) -> DefenseState:
    if _chunk_count(session, lab.id) == 0:
        raise DefenseError(
            "К лабораторной не привязаны обработанные методички."
        )

    questions = _select_questions(session, settings, student.id, lab)

    attempt = Attempt(
        student_id=student.id,
        lab_id=lab.id,
        attempt_number=_next_attempt_number(session, student.id, lab.id),
        status=AttemptStatus.in_progress,
        datetime_start=utcnow(),
    )
    session.add(attempt)
    session.flush()

    if intro_audio is not None:
        try:
            audio_store.save_attempt_start_audio(settings, attempt.id, intro_audio)
        except Exception:
            logger.exception("Не удалось сохранить аудио вступления попытки %s", attempt.id)

    state = {
        "question_ids": [question.id for question in questions],
        "current_index": 0,
        "stage": "question",
        "followups_asked": 0,
        "pending_answer_id": None,
    }

    first_question = questions[0]
    pending = _new_answer(
        attempt,
        first_question.text,
        question_id=first_question.id,
    )
    session.add(pending)
    session.flush()

    state["pending_answer_id"] = pending.id
    state["assistant_stem_cluster"] = str(pending.id)
    _save_state(attempt, state)
    _persist_assistant_speech(
        settings,
        attempt,
        str(pending.id),
        pending.question_text,
    )
    session.commit()
    try:
        answer_prefetch.submit(session, settings, attempt, pending.id)
    except Exception:
        logger.exception("Не удалось запустить предварительный поиск для вопроса")

    return _build_state(session, attempt)


def get_state(session: Session, attempt: Attempt) -> DefenseState:
    return _build_state(session, attempt)


def _fallback_rag_context(session: Session, lab_id: int) -> str:
    chunks = session.scalars(
        select(ManualChunk)
        .join(Manual, ManualChunk.manual_id == Manual.id)
        .join(lab_manuals, lab_manuals.c.manual_id == Manual.id)
        .where(lab_manuals.c.lab_id == lab_id)
        .order_by(ManualChunk.manual_id, ManualChunk.chunk_index)
        .limit(5)
    )
    return "\n\n".join(chunk.text for chunk in chunks)


def _rag_context(
    session: Session,
    settings: Settings,
    lab_id: int,
    query: str,
) -> str:
    try:
        results = rag.search(session, settings, lab_id, query, k=4)
        if results:
            return "\n\n".join(result.text for result in results)
    except (rag.RagError, EmbeddingError):
        pass

    return _fallback_rag_context(session, lab_id)


def _user_prompt(
    question_text: str,
    answer: Answer,
    parent_answer: Answer | None,
    reference_answer: str | None,
    criteria: dict | None,
    context: str,
) -> str:
    parts = [
        f"Вопрос: {question_text}",
        f"Эталонный ответ: {reference_answer or 'не задан'}",
        "Критерии: "
        + json.dumps(criteria or {}, ensure_ascii=False),
    ]

    if parent_answer is not None and parent_answer.recognized_text:
        parts.append(f"Предыдущий ответ студента: {parent_answer.recognized_text}")

    if answer.is_followup:
        parts.append(f"Уточняющий вопрос: {answer.question_text}")

    parts.append(f"Ответ студента: {answer.recognized_text or ''}")
    parts.append("Контекст из методички:\n" + (context or "нет"))
    return "\n\n".join(parts)


def _create_provider(settings: Settings) -> LLMProvider | None:
    try:
        return create_llm_provider(settings)
    except LLMError as exc:
        logger.warning("LLM недоступна для анализа ответа: %s", exc)
        return None


def _analyze(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    answer: Answer,
) -> AnswerAnalysis:
    parent_answer = None
    if answer.is_followup and answer.parent_answer_id:
        parent_answer = session.get(Answer, answer.parent_answer_id)

    main_answer = parent_answer or answer
    question = (
        session.get(Question, main_answer.question_id)
        if main_answer.question_id
        else None
    )

    question_text = main_answer.question_text
    reference = question.reference_answer if question else None
    criteria = question.criteria if question else None
    prefetched = answer_prefetch.take(
        session,
        settings,
        attempt,
        answer.id,
    )
    if prefetched:
        context = prefetched
    else:
        context = _rag_context(
            session,
            settings,
            attempt.lab_id,
            f"{question_text} {answer.recognized_text or ''}",
        )

    request = LLMRequest(
        system=load_prompt(settings, "analyze_answer"),
        user=_user_prompt(
            question_text,
            answer,
            parent_answer,
            reference,
            criteria,
            context,
        ),
        task="answer_analysis",
        question=question_text,
        answer=answer.recognized_text or "",
        reference_answer=reference,
        criteria=criteria,
        context=context,
    )

    provider = _create_provider(settings)
    if provider is not None:
        last_error = "неизвестная ошибка"
        for _attempt in range(settings.llm_max_retries + 1):
            try:
                raw = provider.complete(request)
                return AnswerAnalysis.model_validate_json(raw)
            except (ValidationError, ValueError) as exc:
                last_error = str(exc)[:300]
                logger.warning("Невалидный анализ ответа LLM: %s", last_error)
            except LLMError as exc:
                last_error = str(exc)[:300]
                logger.warning("Ошибка LLM при анализе ответа: %s", last_error)
                break

        logger.warning("Используется fallback-анализ ответа: %s", last_error)

    fallback = synthesize_answer_analysis(
        question_text,
        answer.recognized_text or "",
        reference,
        criteria or {},
        context,
    )
    result = AnswerAnalysis.model_validate(fallback)
    result.needs_review = True
    result.confidence = 0.0
    return result


def _apply_analysis(
    session: Session,
    attempt: Attempt,
    pending: Answer,
    analysis: AnswerAnalysis,
) -> None:
    pending.analysis = analysis.model_dump()
    pending.intermediate_grade = score_to_grade(analysis.score)

    if analysis.needs_review or analysis.confidence < REVIEW_CONFIDENCE:
        pending.needs_review = True
        attempt.needs_review = True

    if pending.is_followup and pending.parent_answer_id:
        main_answer = session.get(Answer, pending.parent_answer_id)
        if main_answer is not None:
            followups = list(
                session.scalars(
                    select(Answer).where(
                        Answer.parent_answer_id == main_answer.id
                    )
                )
            )
            main_answer.intermediate_grade = score_to_grade(
                question_score(main_answer, followups)
            )


def _ensure_transcription(
    session: Session,
    settings: Settings,
    answer: Answer,
) -> None:
    if answer.recognized_text:
        return
    path = audio_store.resolve_audio_path(answer.audio_path, settings)
    if path is None or not path.exists():
        return

    from app.services.transcription import transcribe_bytes

    try:
        transcription = transcribe_bytes(
            path.read_bytes(),
            path.suffix.lower(),
            settings,
        )
    except Exception:
        logger.exception("Не удалось распознать ответ %s", answer.id)
        return
    answer.recognized_text = transcription.text


def process_answer(
    session: Session,
    settings: Settings,
    attempt_id: int,
    answer_id: int,
) -> None:
    attempt = session.get(Attempt, attempt_id)
    answer = session.get(Answer, answer_id)
    if attempt is None or answer is None:
        return
    if answer.analysis:
        return

    _ensure_transcription(session, settings, answer)
    if not answer.recognized_text:
        logger.warning("Ответ %s не распознан, анализ пропущен", answer_id)
        answer.needs_review = True
        attempt.needs_review = True
        session.commit()
        return

    analysis = _analyze(session, settings, attempt, answer)
    _apply_analysis(session, attempt, answer, analysis)
    session.commit()


def _finish_attempt(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    state: dict,
) -> None:
    state["stage"] = "done"
    state["pending_answer_id"] = None
    _save_state(attempt, state)

    attempt.status = AttemptStatus.completed
    attempt.datetime_end = utcnow()
    session.flush()

    grade, justification = compute_final_grade(session, attempt)
    attempt.final_grade = grade
    attempt.justification = justification
    if attempt.needs_review:
        attempt.justification += " Требуется ручная проверка."

    try:
        audio_store.combine_attempt_audio(session, settings, attempt)
    except Exception:
        logger.exception("Не удалось собрать аудио попытки %s", attempt.id)

    try:
        protocol.generate_protocol(session, settings, attempt)
    except Exception:
        logger.exception("Не удалось сформировать протокол попытки %s", attempt.id)


def async_processing_enabled(settings: Settings) -> bool:
    return not (
        settings.asr_provider.strip().lower() == "mock"
        and settings.llm_provider.strip().lower() == "mock"
    )


def submit_answer(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    text: str | None,
    audio: AnswerAudio | None = None,
) -> DefenseState:
    if attempt.status != AttemptStatus.in_progress:
        raise DefenseError("Попытка уже завершена.")

    text = (text or "").strip()
    if not text and audio is None:
        raise DefenseError("Ответ не может быть пустым.")

    state = _load_state(attempt)
    pending_id = state.get("pending_answer_id")
    pending = session.get(Answer, pending_id) if pending_id else None
    if pending is None:
        raise DefenseError("Нет вопроса, ожидающего ответа.")

    pending.timestamp = utcnow()
    if text:
        pending.recognized_text = text

    if audio is not None:
        try:
            pending.audio_path = audio_store.save_answer_audio(
                settings,
                attempt.id,
                pending.id,
                audio,
            )
        except Exception:
            logger.exception("Не удалось сохранить аудио ответа %s", pending.id)

    if pending.is_followup:
        stem_cluster = str(pending.parent_answer_id or pending.id)
    else:
        stem_cluster = str(pending.id)
    state["assistant_stem_cluster"] = stem_cluster
    pending_id = pending.id

    current_index = int(state.get("current_index", 0))
    has_next = current_index + 1 < len(state.get("question_ids", []))
    if async_processing_enabled(settings) and has_next:
        from app.services import answer_processing

        state["current_index"] = current_index + 1
        state["followups_asked"] = 0
        state["stage"] = "question"
        state["pending_answer_id"] = None

        next_question = session.get(
            Question, state["question_ids"][state["current_index"]]
        )
        if next_question is None:
            raise DefenseError("Очередной вопрос был удалён. Начните защиту заново.")

        next_answer = Answer(
            attempt_id=attempt.id,
            question_id=next_question.id,
            question_text=next_question.text,
            is_followup=False,
            asked_at=utcnow(),
        )
        session.add(next_answer)
        session.flush()

        state["pending_answer_id"] = next_answer.id
        state["assistant_stem_cluster"] = str(next_answer.id)
        _save_state(attempt, state)
        _persist_assistant_speech(
            settings,
            attempt,
            str(next_answer.id),
            next_answer.question_text,
        )
        session.commit()
        answer_processing.submit(session, settings, attempt, pending_id)
        try:
            answer_prefetch.submit(session, settings, attempt, next_answer.id)
        except Exception:
            logger.exception("Не удалось запустить предварительный поиск для вопроса")
        return _build_state(session, attempt)

    _ensure_transcription(session, settings, pending)
    if not pending.recognized_text:
        raise DefenseError("Не удалось распознать ответ.")

    analysis = _analyze(session, settings, attempt, pending)
    _apply_analysis(session, attempt, pending, analysis)

    followups_asked = int(state.get("followups_asked", 0))
    followup_allowed = (
        analysis.needs_followup
        and bool(analysis.followup_question)
        and followups_asked < attempt.lab.max_followups
    )

    if followup_allowed:
        main_answer_id = (
            pending.id
            if not pending.is_followup
            else pending.parent_answer_id or pending.id
        )
        state["followups_asked"] = followups_asked + 1
        state["stage"] = "followup"

        followup = Answer(
            attempt_id=attempt.id,
            question_id=None,
            parent_answer_id=main_answer_id,
            question_text=analysis.followup_question or "",
            is_followup=True,
            asked_at=utcnow(),
        )
        session.add(followup)
        session.flush()

        state["pending_answer_id"] = followup.id
        state["assistant_stem_cluster"] = str(followup.id)
        _save_state(attempt, state)
        _persist_assistant_speech(
            settings,
            attempt,
            str(followup.id),
            followup.question_text,
        )
        session.commit()
        try:
            answer_prefetch.submit(session, settings, attempt, followup.id)
        except Exception:
            logger.exception(
                "Не удалось запустить предварительный поиск для уточнения"
            )
        return _build_state(session, attempt)

    state["current_index"] = current_index + 1
    state["followups_asked"] = 0
    state["stage"] = "question"
    state["pending_answer_id"] = None

    if state["current_index"] >= len(state.get("question_ids", [])):
        from app.services import answer_processing

        _save_state(attempt, state)
        session.commit()
        answer_processing.wait(settings, attempt.id)
        session.expire_all()
        _finish_attempt(session, settings, attempt, state)
        session.commit()
        return _build_state(session, attempt)

    next_question = session.get(
        Question, state["question_ids"][state["current_index"]]
    )
    if next_question is None:
        raise DefenseError("Очередной вопрос был удалён. Начните защиту заново.")

    next_answer = Answer(
        attempt_id=attempt.id,
        question_id=next_question.id,
        question_text=next_question.text,
        is_followup=False,
        asked_at=utcnow(),
    )
    session.add(next_answer)
    session.flush()

    state["pending_answer_id"] = next_answer.id
    state["assistant_stem_cluster"] = str(next_answer.id)
    _save_state(attempt, state)
    _persist_assistant_speech(
        settings,
        attempt,
        str(next_answer.id),
        next_answer.question_text,
    )
    session.commit()
    try:
        answer_prefetch.submit(session, settings, attempt, next_answer.id)
    except Exception:
        logger.exception("Не удалось запустить предварительный поиск для вопроса")
    return _build_state(session, attempt)


def abort_attempt(
    session: Session,
    settings: Settings,
    attempt: Attempt,
) -> None:
    if attempt.status != AttemptStatus.in_progress:
        return

    state = _load_state(attempt)
    state["stage"] = "aborted"
    state["pending_answer_id"] = None
    _save_state(attempt, state)

    attempt.status = AttemptStatus.failed
    attempt.datetime_end = utcnow()
    attempt.justification = "Попытка прервана студентом."
    session.commit()

    from app.services import answer_processing

    answer_processing.wait(settings, attempt.id)
    session.expire_all()
    attempt = session.get(Attempt, attempt.id)
    if attempt is None:
        return

    try:
        audio_store.combine_attempt_audio(session, settings, attempt)
    except Exception:
        logger.exception("Не удалось собрать аудио попытки %s", attempt.id)

    try:
        protocol.generate_protocol(session, settings, attempt)
    except Exception:
        logger.exception("Не удалось сформировать протокол попытки %s", attempt.id)

    session.commit()
