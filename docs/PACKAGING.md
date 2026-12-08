# Поставка, запуск и резервное копирование

## Установка

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
source .venv/bin/activate
python -m app
```

Или одной командой: `bash run.sh` / `run.bat`.

`ffmpeg` не обязателен в системе: используется встроенный бинарник
`imageio-ffmpeg`. Свой путь задаётся `ASSISTANT_FFMPEG_BINARY`.

## Обновление

```bash
uv pip install --python .venv/bin/python -e ".[dev]"
python -m alembic upgrade head
```

`run.sh` делает это автоматически.

## Резервное копирование (DR-04)

```bash
python -m app.backup --output backups
```

В zip попадают:

- согласованный снимок SQLite (`db/app.db`);
- `audio/` — оригиналы и собранные записи;
- `protocols/` — TXT/PDF;
- `manuals/` — загруженные пособия;
- `settings.json` — рантайм-настройки.

Индексы FAISS не копируются: они перестраиваются из методичек.

## Порт и адрес

- по умолчанию `127.0.0.1:8000`;
- меняются в `.env` (`ASSISTANT_HOST`, `ASSISTANT_PORT`);
- сервер не должен слушать `0.0.0.0`.

## PyInstaller (опционально)

Один исполняемый файл не входит в обязательную поставку: для локального
приложения достаточно `run.sh`/`run.bat`. При необходимости в spec нужно
включить `app/templates`, `app/static`, `prompts`, `app/db/migrations` и
`alembic.ini`, а также hidden imports uvicorn/faster-whisper. Хранилище
следует размещать рядом с исполняемым файлом, а не внутри временного каталога
PyInstaller.

## Логи

- `storage/logs/app.log` — общий журнал;
- `storage/logs/defense.log` — события защиты.
