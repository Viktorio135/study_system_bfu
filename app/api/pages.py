from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.templating import templates

router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"section": "home"})


@router.get("/teacher", response_class=HTMLResponse)
def teacher_dashboard(request: Request):
    return templates.TemplateResponse(request, "teacher/dashboard.html", {"section": "teacher"})


@router.get("/teacher/students", response_class=HTMLResponse)
def teacher_students(request: Request):
    return templates.TemplateResponse(request, "teacher/students.html", {"section": "teacher"})


@router.get("/teacher/labs", response_class=HTMLResponse)
def teacher_labs(request: Request):
    return templates.TemplateResponse(request, "teacher/labs.html", {"section": "teacher"})


@router.get("/teacher/manuals", response_class=HTMLResponse)
def teacher_manuals(request: Request):
    return templates.TemplateResponse(request, "teacher/manuals.html", {"section": "teacher"})


@router.get("/teacher/audio", response_class=HTMLResponse)
def teacher_audio(request: Request):
    return templates.TemplateResponse(request, "teacher/audio.html", {"section": "teacher"})


@router.get("/teacher/attempts", response_class=HTMLResponse)
def teacher_attempts(request: Request):
    return templates.TemplateResponse(request, "teacher/attempts.html", {"section": "teacher"})


@router.get("/teacher/settings", response_class=HTMLResponse)
def teacher_settings(request: Request):
    return templates.TemplateResponse(request, "teacher/settings.html", {"section": "teacher"})


@router.get("/student", response_class=HTMLResponse)
def student_home(request: Request):
    return templates.TemplateResponse(request, "student/index.html", {"section": "student"})
