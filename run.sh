#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
DEPS_CHECK="import fastapi, uvicorn, jinja2, sqlalchemy, alembic, openpyxl, pypdf, docx, faiss, numpy, httpx, faster_whisper, imageio_ffmpeg, rapidfuzz, reportlab"

UV_AVAILABLE=0
if command -v uv >/dev/null 2>&1; then
  UV_AVAILABLE=1
fi

if [ ! -d ".venv" ]; then
  if [ "$UV_AVAILABLE" -eq 1 ]; then
    echo "Создаю виртуальное окружение .venv через uv"
    uv venv .venv
  else
    if ! command -v "$PYTHON" >/dev/null 2>&1; then
      echo "Ошибка: Python 3.11+ не найден (${PYTHON})." >&2
      exit 1
    fi
    echo "Создаю виртуальное окружение .venv"
    "$PYTHON" -m venv .venv
  fi
fi

if [ ! -f ".venv/bin/activate" ]; then
  echo "Ошибка: окружение .venv повреждено. Удалите каталог .venv и повторите." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "$DEPS_CHECK" >/dev/null 2>&1; then
  echo "Устанавливаю зависимости"
  if [ "$UV_AVAILABLE" -eq 1 ]; then
    uv pip install --python ".venv/bin/python" -e ".[dev]"
  else
    if ! python -m pip --version >/dev/null 2>&1; then
      python -m ensurepip --upgrade
    fi
    python -m pip install --quiet --upgrade pip
    python -m pip install --quiet -e ".[dev]"
  fi
fi

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Создан .env из .env.example"
fi

echo "Проверяю/устанавливаю Ollama и модель"
if ! python -m app.ollama_setup; then
  echo "Предупреждение: Ollama/модель не подготовлены. Приложение запустится с fallback/mock." >&2
fi

echo "Проверяю модель распознавания речи"
if ! python -m app.asr_setup; then
  echo "Предупреждение: ASR-модель не подготовлена. Распознавание может не работать." >&2
fi

echo "Применяю миграции БД"
python -m alembic upgrade head

exec python -m app
