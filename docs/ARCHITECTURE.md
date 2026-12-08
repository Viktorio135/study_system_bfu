# Архитектура

## Компоненты

```mermaid
flowchart LR
    Browser[Браузер: Jinja2 + JS] -->|HTTP 127.0.0.1| API[FastAPI]
    API --> DB[(SQLite)]
    API --> Files[storage: manuals, audio, protocols, indexes]
    API --> Services[Сервисы: защита, оценивание, протоколы, настройки]
    Services --> RAG[FAISS + эмбеддинги]
    Services --> ASR[ASR: faster-whisper / mock]
    Services --> LLM[LLM: Ollama / mock / external*]
    Services --> TTS[TTS: браузер / Piper]
    ASR --> FFmpeg[ffmpeg]
    API --> Templates[Локальные шаблоны/статика]
```

`*` внешняя LLM разрешена только на предобработке и только при явном включении.
На защите внешние провайдеры блокируются.

## Слои

- `app/api/*` — HTTP-роутеры, валидация на границе (Pydantic).
- `app/services/*` — доменная логика: импорт, чанкинг, RAG, предобработка,
  идентификация, защита, оценивание, аудио, протоколы, настройки.
- `app/providers/*` — сменные ASR/LLM/TTS/embeddings-провайдеры.
- `app/db/*` — ORM-модели, сессии, миграции.
- `app/templates`, `app/static` — локальный интерфейс без CDN.

## Поток предобработки

1. Преподаватель загружает PDF/DOCX/TXT.
2. `manual_processing` извлекает текст и режет на чанки с метаданными.
3. `rag` строит эмбеддинги и FAISS-индекс лабы (вручную).
4. `preprocessing` генерирует вопросы/эталоны/критерии (mock/Ollama/external),
   валидирует JSON, сохраняет в `questions`.
5. Преподаватель правит результаты.

## Поток защиты

```mermaid
sequenceDiagram
    participant S as Студент
    participant UI as Браузер
    participant API as FastAPI
    participant Def as Defense
    S->>UI: «Начать защиту», называет ФИО/группу/лабу
    UI->>API: аудио
    API->>API: ffmpeg → WAV → ASR
    API->>API: identity (fuzzy)
    API-->>UI: подтверждение / ошибки
    UI->>API: подтверждение → start
    API->>Def: создать попытку и вопросы
    loop Вопросы и уточнения
        Def-->>UI: вопрос
        UI->>API: ответ (аудио/текст)
        API->>Def: ASR → RAG → LLM-анализ
        Def-->>UI: уточнение или следующий вопрос
    end
    Def->>Def: итоговая оценка + обоснование
    Def->>Def: аудио + протокол TXT/PDF
    Def-->>UI: результат
```

## Хранилище

- SQLite: `storage/db/app.db` (миграции Alembic).
- Методички: `storage/manuals/`.
- Аудио: `storage/audio/attempt_<id>/` (оригиналы ответов, `full.wav`,
  `full.webm`).
- Протоколы: `storage/protocols/attempt_<id>.txt|pdf`.
- Индексы: `storage/indexes/lab_<id>.faiss|json`.
- Настройки: `storage/settings.json`.
- Логи: `storage/logs/app.log`, `storage/logs/defense.log`.

## Безопасность и офлайн

- bind только на `127.0.0.1`;
- нет CDN и внешних статических ресурсов;
- внешние LLM отключены по умолчанию и блокируются в защите;
- персональные данные и аудио не покидают машину;
- `python -m app.offline_check` проверяет конфигурацию.

## Ключевые решения

- Провайдеры за интерфейсами: mock для тестов и офлайн-демо, локальные модели
  для реальной работы.
- Детерминированная итоговая оценка (см. `docs/GRADING.md`).
- Состояние попытки в `attempts.state` + «ожидающие» строки `answers`.
- Аудио сохраняется по ответам и собирается в общий файл.
