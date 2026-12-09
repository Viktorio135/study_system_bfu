from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.audio import router as audio_router
from app.api.attempts import router as attempts_router
from app.api.defense import router as defense_router
from app.api.identity import router as identity_router
from app.api.labs import questions_router, router as labs_router
from app.api.manuals import router as manuals_router
from app.api.pages import router as pages_router
from app.api.preprocessing import router as preprocessing_router
from app.api.rag import router as rag_router
from app.api.settings import router as settings_router
from app.api.students import router as students_router
from app.config import Settings, get_settings
from app.logging_config import setup_logging
from app.ssl_config import configure_ssl_certificates
from app.templating import templates

configure_ssl_certificates(get_settings().ssl_cert_file)

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_logging(settings)
        settings.ensure_dirs()
        logger.info("Запуск %s v%s на %s", settings.app_name, settings.version, settings.url)
        yield
        logger.info("Остановка приложения")

    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.mount("/static", StaticFiles(directory=settings.static_dir), name="static")

    @app.middleware("http")
    async def disable_cache_for_ui(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith(("/static", "/teacher", "/student")):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    app.include_router(pages_router)
    app.include_router(students_router)
    app.include_router(labs_router)
    app.include_router(questions_router)
    app.include_router(manuals_router)
    app.include_router(rag_router)
    app.include_router(preprocessing_router)
    app.include_router(audio_router)
    app.include_router(identity_router)
    app.include_router(defense_router)
    app.include_router(attempts_router)
    app.include_router(settings_router)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name, "version": settings.version}

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api"):
            return JSONResponse(
                {"detail": exc.detail, "code": "http_error"},
                status_code=exc.status_code,
            )
        return templates.TemplateResponse(
            request,
            "error.html",
            {"section": None, "status_code": exc.status_code, "message": exc.detail},
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Необработанная ошибка на %s", request.url.path)
        if request.url.path.startswith("/api"):
            return JSONResponse(
                {"detail": "Внутренняя ошибка сервера", "code": "internal_error"},
                status_code=500,
            )
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "section": None,
                "status_code": 500,
                "message": "Внутренняя ошибка сервера. Подробности в журнале.",
            },
            status_code=500,
        )

    return app


app = create_app()
