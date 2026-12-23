from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import Attempt
from app.services import defense

logger = logging.getLogger(__name__)

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="answer-processing")
_PENDING: dict[tuple[str, int, int], Future] = {}


def _key(settings: Settings, attempt_id: int, answer_id: int) -> tuple[str, int, int]:
    return (str(settings.db_url or settings.db_path), attempt_id, answer_id)


def submit(
    session: Session,
    settings: Settings,
    attempt: Attempt,
    answer_id: int,
) -> None:
    key = _key(settings, attempt.id, answer_id)
    if key in _PENDING:
        return

    attempt_id = attempt.id
    bind = session.get_bind()
    factory = sessionmaker(
        bind=bind,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    def run() -> None:
        try:
            with factory() as local_session:
                defense.process_answer(local_session, settings, attempt_id, answer_id)
        except Exception:
            logger.exception(
                "Ошибка фоновой обработки ответа %s попытки %s",
                answer_id,
                attempt_id,
            )

    _PENDING[key] = _EXECUTOR.submit(run)


def wait(
    settings: Settings,
    attempt_id: int,
    answer_id: int | None = None,
) -> None:
    db_key = str(settings.db_url or settings.db_path)
    keys = [
        key
        for key in list(_PENDING)
        if key[0] == db_key
        and key[1] == attempt_id
        and (answer_id is None or key[2] == answer_id)
    ]
    for key in keys:
        future = _PENDING.pop(key, None)
        if future is None:
            continue
        try:
            future.result()
        except Exception:
            logger.exception("Не удалось дождаться обработки ответа")
