from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class IndexInfoOut(BaseModel):
    exists: bool
    chunk_count: int
    actual_chunk_count: int
    built_at: datetime | None
    provider: str
    model: str
    dim: int | None
    stale: bool


class RagSearchResult(BaseModel):
    chunk_id: int
    manual_id: int
    manual_title: str
    score: float
    page: int | None
    section: str | None
    heading: str | None
    text: str


class RagSearchResponse(BaseModel):
    query: str
    results: list[RagSearchResult]
