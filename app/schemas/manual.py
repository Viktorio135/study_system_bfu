from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import ManualFormat, ManualStatus


class LabRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: int
    title: str


class ManualOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    original_name: str
    format: ManualFormat
    status: ManualStatus
    local_only: bool
    size_bytes: int | None
    error: str | None
    processed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    chunk_count: int = 0
    labs: list[LabRef] = Field(default_factory=list)


class ManualList(BaseModel):
    items: list[ManualOut]
    total: int


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    manual_id: int
    chunk_index: int
    text: str
    page: int | None
    section: str | None
    heading: str | None


class ChunkList(BaseModel):
    items: list[ChunkOut]
    total: int
