@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv" (
    where uv >nul 2>&1
    if errorlevel 1 (
        echo Создаю виртуальное окружение .venv
        py -3 -m venv .venv 2>nul || python -m venv .venv
    ) else (
        echo Создаю виртуальное окружение .venv через uv
        uv venv .venv
    )
)

if not exist ".venv\Scripts\activate.bat" (
    echo Ошибка: окружение .venv повреждено. Удалите каталог .venv и повторите.
    exit /b 1
)

call ".venv\Scripts\activate.bat"

python -c "import fastapi, uvicorn, jinja2, sqlalchemy, alembic, openpyxl, pypdf, docx, faiss, numpy, httpx, faster_whisper, imageio_ffmpeg, rapidfuzz, reportlab" >nul 2>&1
if errorlevel 1 (
    echo Устанавливаю зависимости
    where uv >nul 2>&1
    if errorlevel 1 (
        python -m ensurepip --upgrade
        python -m pip install --quiet --upgrade pip
        python -m pip install --quiet -e ".[dev]"
    ) else (
        uv pip install --python ".venv\Scripts\python.exe" -e ".[dev]"
    )
)

if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo Создан .env из .env.example
)

echo Проверяю/устанавливаю Ollama и модель
python -m app.ollama_setup
if errorlevel 1 echo Предупреждение: Ollama/модель не подготовлены, приложение запустится с fallback/mock.

echo Проверяю модель распознавания речи
python -m app.asr_setup
if errorlevel 1 echo Предупреждение: ASR-модель не подготовлена, распознавание может не работать.

echo Применяю миграции БД
python -m alembic upgrade head
if errorlevel 1 (
    echo Ошибка миграции БД
    exit /b 1
)

python -m app
endlocal
