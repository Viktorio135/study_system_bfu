"""Состояние попытки защиты и время вопроса

Revision ID: 0002_defense_state
Revises: 0001_initial
Create Date: 2026-10-23 00:00:00

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_defense_state"
down_revision: str | None = "0001_initial"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("attempts", sa.Column("state", sa.JSON(), nullable=True))
    op.add_column(
        "answers",
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("answers", "asked_at")
    op.drop_column("attempts", "state")
