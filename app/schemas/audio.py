from __future__ import annotations

from pydantic import BaseModel


class ASRResultOut(BaseModel):
    text: str
    provider: str
    model: str


class ASRInfo(BaseModel):
    provider: str
    model: str
