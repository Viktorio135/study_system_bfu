# AGENTS.md — инструкции для следующей ИИ

Этот файл — точка входа для любой ИИ/разработчика, который продолжит проект.
Проект уже реализован по всем 15 этапам; не нужно переписывать его с нуля.
`agent.md` — журнал этапов и решений, `docs/REPORT.md` — текст отчёта,
`docs/READINESS.md` — аудит готовности.

## 1. Что это за проект

Локальное веб-приложение «ИИ-ассистент преподавателя» для устной защиты
лабораторных работ. Работает офлайн на этапе защиты: идентификация студента,
вопросы по методичке, запись/распознавание ответов, уточнения, оценка,
аудио и протокол.

Стек: Python 3.11+, FastAPI, SQLite (SQLAlchemy 2.0 + Alembic), FAISS,
faster-whisper, Ollama (Qwen2.5), Jinja2 + ванильный JS/CSS, reportlab,
imageio-ffmpeg.

## 2. Жёсткие правила

1. **Всё на Python.** Без Node/npm/сборщиков/CDN.
2. **На защите нет интернета.** Внешние LLM (`external`) запрещены в защите;
   допускаются только на предобработке и только при явном включении.
3. **Тесты не зависят от `.env`.** `tests/conftest.py` принудительно ставит
   `asr_provider=mock`, `llm_provider=mock`, `tts_provider=browser`,
   `embedding_provider=hashing`. Не убирать это.
4. **Секреты только в `.env`.** `ASSISTANT_LLM_API_KEY` не пишется в
   `storage/settings.json` и не логируется.
5. **Не коммитить** `.venv`, `storage/`, `backups/`, `.env`, сгенерированные
   аудио/протоколы.
6. **Не менять схему БД без миграции** Alembic.
7. **Внешний вид** — локальные `app/templates`, `app/static`, без внешних
   шрифтов/иконок.

## 3. Быстрые команды

```bash
bash run.sh                      # venv/uv, зависимости, миграции, сервер
pytest                           # unit + integration
ruff check .
python -m app.offline_check
python -m app.backup --output backups
uv pip install -e ".[dev,e2e]"
playwright install chromium
RUN_E2E=1 pytest -m e2e
```

## 4. Карта кода

- `app/main.py` — FastAPI, роутеры, обработчики ошибок.
- `app/config.py` — pydantic-settings, пути, дефолты.
- `app/api/*` — HTTP-роутеры:
  - `students`, `labs`, `manuals`, `rag`, `preprocessing`,
  - `audio`, `identity`, `defense`, `attempts`, `settings`.
- `app/services/*`:
  - `student_io`, `students` — импорт/экспорт/CRUD;
  - `manual_processing`, `manuals` — текст/чанки/статусы;
  - `rag` — FAISS-индекс, поиск, инвалидация;
  - `preprocessing` — генерация вопросов/эталонов/критериев;
  - `identity` — ФИО/группа/лаба, rapidfuzz;
  - `defense`, `grading` — диалог, уточнения, оценки;
  - `audio`, `audio_store`, `transcription` — ffmpeg/ASR/сборка аудио;
  - `protocol`, `attempts` — протоколы, история, ручная правка;
  - `app_settings`, `system_status`, `ollama_bootstrap` — настройки/диагностика;
  - `readiness` — готовность лабы;
  - `text_io`, `question_io`, `prompts`.
- `app/providers/*` — `asr`, `llm`, `tts`, `embeddings`, `deterministic`.
- `app/db/*` — модели, сессия, миграции, seed.
- `prompts/v1/*` — версионируемые промпты.
- `app/templates`, `app/static` — UI.
- `tests/*` — тесты; `tests/e2e` — Playwright (opt-in).

## 5. Ключевые инварианты

- `get_settings()` — базовый конфиг; `runtime_settings()` (app/api/deps.py)
  накладывает `storage/settings.json`.
- Ollama по умолчанию; при `python -m app` `ollama_bootstrap` проверяет/
  запускает Ollama и скачивает модель с прогрессом.
- `run.sh`/`run.bat` вызывают `python -m app.ollama_setup`: при отсутствии
  Ollama ставят её (Homebrew / winget / официальный скрипт), запускают и
  скачивают модель. Фоновая подготовка в сервере **не устанавливает** Ollama —
  только проверяет/запускает.
- Base URL Ollama нормализуется (убираются `/api/tags`, `/api/chat`, `/api`).
- Внешние LLM блокируются в `defense`, `preprocessing` разрешает только при
  `allow_external_llm=true` и не для `local_only`.
- Оценка итоговая — детерминированная (`docs/GRADING.md`), LLM даёт только
  `score`/обоснование.
- `needs_review` при `confidence < 0.5` и fallback.
- Вопросы преподавателя имеют приоритет над сгенерированными.
- Индекс FAISS строится по лабе и инвалидируется при изменении корпуса.
- Аудио: оригинал каждого ответа + `full.wav` + `full.webm`.
- Протоколы TXT/PDF генерируются при завершении и по запросу.

## 6. Известные ограничения (не «баги на исправление» без запроса)

- Mock — шаблонно-терминальная генерация, не семантика.
- Аудио содержит ответы студента; TTS вопросов микрофоном не пишется.
- Сканы PDF без текста не распознаются (OCR вне ТЗ).
- PDF-протокол зависит от системного TTF; TXT всегда корректен.
- FR-M-05: определения/термины не хранятся отдельным артефактом.
- FR-M-08: уточнения формируются в рантайме.
- PyInstaller не входит в поставку.
- NFR-07 (производительность) не измерялась.

## 7. Что осталось сделать (ручные задачи)

1. Провести 3 реальные защиты (одна повторная) и сложить в
   `docs/defenses/defense_01…03/` протоколы TXT/PDF и аудио WAV/WebM.
2. Вставить в `docs/REPORT.md` скриншоты по маркерам `[[СКРИНШОТ …]]`.
3. Вставить фактический вывод `pytest` вместо `[[ВСТАВИТЬ ВЫВОД pytest]]`.
4. Заполнить титульный лист и таблицу защит.
5. Пройти офлайн-сценарий при выключенной сети.
6. Собрать DOCX по ГОСТ (промпт: `docs/GOST_DOCX_PROMPT.md`).

Не выдумывать результаты тестов и защиты. Если чего-то нет — оставить
placeholder и сообщить пользователю.

## 8. Как проверять изменения

```bash
pytest tests/test_<area>.py
pytest
ruff check .
python -m app.offline_check
```

Перед коммитом проверить, что:
- тесты не ходят в сеть и не зависят от `.env`;
- внешние LLM не вызываются в защите;
- миграции согласованы с моделями;
- новые поля настроек добавлены в `MUTABLE_FIELDS`, схему и UI.

## 9. Как дополнять отчёт и документацию

- Технические разделы отчёта уже заполнены по коду.
- Скриншоты: заменяй маркеры `[[СКРИНШОТ N — ...]]` на рисунок + подпись
  «Рисунок N — ...», сохраняя нумерацию.
- Не менять факты о моделях/алгоритмах без изменения кода.
- Ссылки на внутренние документы: `docs/ARCHITECTURE.md`,
  `docs/MODELS.md`, `docs/GRADING.md`, `docs/TESTING.md`,
  `docs/OFFLINE.md`, `docs/READINESS.md`.

## 10. Стиль кода

- Python 3.11+, типизация, Pydantic на границах.
- Без комментариев-шума; docstring только для неочевидного.
- Русские пользовательские сообщения, английские имена в коде.
- Форматирование ruff; строки до 100 символов.
