from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

FIELD_LABELS = {
    "last_name": "Фамилия",
    "first_name": "Имя",
    "middle_name": "Отчество",
    "group_name": "Группа",
}


def _clean(value: object) -> str:
    return str(value).replace("\u00a0", " ").strip()


class StudentCreate(BaseModel):
    last_name: str = Field(max_length=100)
    first_name: str = Field(max_length=100)
    middle_name: str = Field(max_length=100)
    group_name: str = Field(max_length=50)

    @field_validator("last_name", "first_name", "middle_name", "group_name", mode="before")
    @classmethod
    def _normalize(cls, value: object, info: ValidationInfo) -> str:
        if value is None or not _clean(value):
            raise ValueError(f"Поле «{FIELD_LABELS[info.field_name]}» обязательно")
        return _clean(value)


class StudentUpdate(BaseModel):
    last_name: str | None = Field(default=None, max_length=100)
    first_name: str | None = Field(default=None, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    group_name: str | None = Field(default=None, max_length=50)

    @field_validator("last_name", "first_name", "middle_name", "group_name", mode="before")
    @classmethod
    def _normalize(cls, value: object, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError(f"Поле «{FIELD_LABELS[info.field_name]}» не может быть пустым")
        return cleaned


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    last_name: str
    first_name: str
    middle_name: str
    group_name: str
    full_name: str
    created_at: datetime
    updated_at: datetime


class StudentList(BaseModel):
    items: list[StudentOut]
    total: int


class GroupList(BaseModel):
    items: list[str]


class ImportRowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    imported: int
    skipped: int
    total: int
    errors: list[ImportRowError]
