# Запуск и разработка

## Требования

- Python 3.11 или новее
- macOS, Linux или Windows
- Свободный порт `8000` (по умолчанию)
- `ffmpeg` — опционально: если в PATH нет, используется встроенный бинарник
  из `imageio-ffmpeg`; можно задать свой путь через `ASSISTANT_FFMPEG_BINARY`
- Ollama (опционально) — для локальной LLM
- Piper + голосовая модель (опционально) — для серверного TTS

## Быстрый запуск

```bash
bash run.sh
```

Windows:

```bat
run.bat
```

Скрипт создаёт `.venv`, устанавливает зависимости, копирует `.env.example` в `.env`
и запускает сервер. Браузер открывается автоматически на `http://127.0.0.1:8000`.

Если установлен `uv`, скрипт использует `uv venv` и `uv pip install`; иначе —
`python -m venv` и `pip`. Существующее окружение без `pip` (созданное через `uv`)
поддерживается.

Отключить автооткрытие браузера: `ASSISTANT_OPEN_BROWSER=false` в `.env`.

## Ручной запуск

С `uv` (рекомендуется):

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
source .venv/bin/activate
python -m app
```

С `pip`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m app
```

## База данных

```bash
alembic upgrade head      # создать/обновить схему
alembic downgrade -1      # откатить последнюю миграцию
python -m app.db.seed     # демо-студенты и лабораторные (идемпотентно)
```

`run.sh` / `run.bat` применяют миграции автоматически перед запуском.
Файл БД: `storage/db/app.db` (SQLite, WAL не включён).

## Проверки

```bash
pytest               # полный набор unit/integration
ruff check .
```

E2E (опционально):

```bash
uv pip install -e ".[dev,e2e]"
playwright install chromium
RUN_E2E=1 pytest -m e2e
```

Матрица покрытия требований и ручные сценарии: `docs/TESTING.md`.

## Офлайн и резервные копии

```bash
python -m app.offline_check          # проверка loopback/CDN/провайдеров
python -m app.backup --output backups  # БД, аудио, протоколы, пособия, настройки
```

Подробно: `docs/OFFLINE.md`, `docs/PACKAGING.md`.

## Адреса

| Адрес | Назначение |
|---|---|
| `/` | Главная |
| `/teacher` | Кабинет преподавателя |
| `/teacher/students` | Студенты: импорт, поиск, правка, экспорт |
| `/teacher/labs` | Лабораторные работы и перечни вопросов |
| `/teacher/manuals` | Методички: загрузка, чанки, привязка к лабам |
| `/teacher/attempts` | История защит: фильтры, статистика, динамика, правка |
| `/teacher/audio` | Проверка микрофона, ASR и TTS |
| `/teacher/settings` | Настройки моделей, провайдеров и диагностика |
| `/student` | Режим студента: идентификация и устная защита |
| `/health` | Проверка сервера (JSON) |
| `/docs` | OpenAPI-документация FastAPI |

API студентов: `/api/students` (CRUD), `/api/students/import`, `/api/students/export`,
`/api/students/groups`.

API лабораторных: `/api/labs` (CRUD), `/api/labs/{id}/questions`,
`/api/labs/{id}/questions/import`, `/api/questions/{id}` (правка/удаление).

API методичек: `/api/manuals` (список/загрузка), `/api/manuals/{id}`,
`/api/manuals/{id}/chunks`, `/api/manuals/{id}/labs/{lab_id}`,
`/api/labs/{id}/manuals`.

API RAG: `/api/labs/{id}/index` (GET/POST/DELETE), `/api/labs/{id}/search?q=...&k=5`.
Индексы хранятся в `storage/indexes/`.

API предобработки: `POST /api/labs/{id}/preprocess?force=false` — генерация
недостающих вопросов, эталонов и критериев.

API аудио: `POST /api/asr/transcribe` (multipart), `GET /api/tts/info`,
`POST /api/tts/synthesize` (только для серверного TTS).

API идентификации: `POST /api/identity/recognize` (multipart),
`POST /api/identity/parse` (JSON `{"text": "..."}`).

API защиты: `POST /api/defense/start`, `GET /api/defense/{id}`,
`POST /api/defense/{id}/answer` (JSON), `POST /api/defense/{id}/answer-audio`
(multipart), `POST /api/defense/{id}/abort`.

API результатов: `GET /api/attempts` (фильтры: `q`, `group`, `student_id`,
`lab_id`, `status`, `needs_review`, `sort`), `GET /api/attempts/stats`,
`GET /api/attempts/dynamics?student_id=&lab_id=`, `GET /api/attempts/{id}`,
`PATCH /api/attempts/{id}/grade`, `GET /api/attempts/{id}/protocol?format=txt|pdf`,
`GET /api/attempts/{id}/audio?format=wav|webm`.

API настроек: `GET /api/settings`, `PUT /api/settings`, `POST /api/settings/reset`,
`GET /api/settings/status`. Переопределения хранятся в `storage/settings.json`
и применяются к новым запросам.
Страница преподавателя: `/teacher/attempts`.
Алгоритм оценивания: `docs/GRADING.md`.
Алгоритм оценивания: `docs/GRADING.md`.

## Структура данных

Всё локальное хранится в `storage/`:

- `storage/db/app.db` — SQLite (схема создаётся миграциями)
- `storage/manuals/` — методические пособия
- `storage/audio/` — аудиозаписи защит
- `storage/protocols/` — экспортированные протоколы
- `storage/indexes/` — векторные индексы
- `storage/logs/app.log` — общий журнал
- `storage/logs/defense.log` — журнал этапа защиты

## Эмбеддинги и индекс

По умолчанию используется провайдер `hashing` — детерминированные лексические
эмбеддинги без тяжёлых моделей. Для семантического поиска установите
`sentence-transformers` и задайте в `.env`:

```
ASSISTANT_EMBEDDING_PROVIDER=sentence_transformers
ASSISTANT_EMBEDDING_MODEL=intfloat/multilingual-e5-small
```

После смены модели перестройте индекс в разделе «Лабораторные работы».
Индекс хранится в `storage/indexes/lab_<id>.faiss` и перестраивается вручную.

## LLM и предобработка

По умолчанию `ASSISTANT_LLM_PROVIDER=ollama`, `ASSISTANT_ASR_PROVIDER=faster_whisper`.
При запуске `run.sh`/`run.bat` до старта сервера выполняются шаги:

1. установка Ollama при отсутствии (Homebrew / winget / официальный скрипт);
2. запуск Ollama при необходимости;
3. скачивание `qwen2.5:7b-instruct` (≈4,7 ГБ);
4. скачивание ASR-модели faster-whisper `small` (≈500 МБ).

Нужен интернет один раз и права на установку. Прогресс отображается в
терминале, затем в `/teacher/settings`. Отключить автоустановку LLM:
`ASSISTANT_LLM_AUTO_INSTALL=false`.

Ручная подготовка без запуска сервера:

```bash
python -m app.ollama_setup
python -m app.asr_setup
```

При ошибках `EOF`/`connection reset`/`timeout` проверьте сеть, VPN и прокси;
загрузка LLM повторяется до 3 раз. Если 7B-модель не скачивается, можно
выбрать меньшую (`qwen2.5:3b-instruct`) в `/teacher/settings`. Если Hugging
Face недоступен, перенесите кэш `~/.cache/huggingface/hub/models--Systran--faster-whisper-small`
с другой машины или используйте зеркало `HF_ENDPOINT`.

Для полностью детерминированного режима без модели:

```
ASSISTANT_LLM_PROVIDER=mock
```

Для реальной модели:

```
ASSISTANT_LLM_PROVIDER=ollama
ASSISTANT_LLM_MODEL=qwen2.5:7b-instruct
ASSISTANT_LLM_BASE_URL=http://127.0.0.1:11434
```

Модель должна быть загружена в Ollama (`ollama pull qwen2.5:7b-instruct`).
Внешняя LLM (`provider=external`) дополнительно требует
`ASSISTANT_ALLOW_EXTERNAL_LLM=true` и используется только для предобработки.
Материалы с флагом «только локально» блокируют внешнюю LLM.

## ASR и TTS

Распознавание по умолчанию работает на `mock` (фиксированный текст) — для проверки
интерфейса. Локальное распознавание:

```
ASSISTANT_ASR_PROVIDER=faster_whisper
ASSISTANT_ASR_MODEL=small
ASSISTANT_ASR_DEVICE=cpu
ASSISTANT_ASR_COMPUTE_TYPE=int8
```

Модель faster-whisper скачивается при первом распознавании. Сделайте это заранее,
чтобы защита проходила без интернета.

В faster-whisper 1.2.1 есть несовместимость с PyAV 19 (удалён параметр
`metadata_errors`). Приложение применяет совместимость-обёртку автоматически.
Альтернатива — зафиксировать `av<19` вручную.

Конвертация WebM/Opus → WAV выполняется через ffmpeg. Порядок поиска: значение
`ASSISTANT_FFMPEG_BINARY` → `ffmpeg` в PATH → встроенный бинарник `imageio-ffmpeg`
(устанавливается вместе с проектом). WAV-файлы принимаются и без ffmpeg.

TTS по умолчанию — браузерный `speechSynthesis`. Для серверного синтеза установите
Piper и задайте `ASSISTANT_TTS_PROVIDER=piper`, `ASSISTANT_PIPER_MODEL_PATH`.
Страница проверки: `/teacher/audio`.

## Частые проблемы

**Порт занят.** Измените `ASSISTANT_PORT` в `.env` или остановите процесс:
`lsof -i :8000` (macOS/Linux), `netstat -ano | findstr :8000` (Windows).

**Не тот Python.** Укажите интерпретатор: `PYTHON=python3.12 bash run.sh`.

**Скрипт не запускается на macOS/Linux.** Выполните `chmod +x run.sh` либо
запускайте через `bash run.sh`.

**faiss не импортируется на macOS.** Установите OpenMP: `brew install libomp`
и переустановите `faiss-cpu`.

**ffmpeg не найден.** Переустановите зависимости (`pip install -e ".[dev]"`) —
в `imageio-ffmpeg` входит бинарник. Либо установите ffmpeg вручную
(`brew install ffmpeg`) и/или задайте `ASSISTANT_FFMPEG_BINARY=/путь/к/ffmpeg`.

**CERTIFICATE_VERIFY_FAILED при загрузке модели ASR.** На macOS/Windows
HuggingFace использует системное хранилище сертификатов (truststore); на Linux —
`certifi`. Приложение очищает сторонние `SSL_CERT_FILE`/`SSL_CERT_DIR` на
macOS/Windows, чтобы не ломать системное хранилище. Проверка:

```bash
python -m app.ssl_check
```

Смотрите строку `httpx2 (как HuggingFace)` и `httpx2 (системное хранилище)`.
Если обе падают, TLS, вероятно, инспектируется прокси/антивирусом. Тогда нужен
корпоративный CA-бандл:

```bash
security find-certificate -a -p /Library/Keychains/System.keychain > /tmp/ca-bundle.pem
security find-certificate -a -p /System/Library/Keychains/SystemRootCertificates.keychain >> /tmp/ca-bundle.pem
```

и в `.env`:

```env
ASSISTANT_SSL_CERT_FILE=/tmp/ca-bundle.pem
```

После исправления удалите недокачанную модель:

```bash
rm -rf ~/.cache/huggingface/hub/models--Systran--faster-whisper-small
```
