from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "students",
    "labs",
    "manuals",
    "lab_manuals",
    "manual_chunks",
    "questions",
    "attempts",
    "answers",
    "settings",
}


def _alembic_config(db_path: Path) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "app" / "db" / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    config.attributes["configure_logger"] = False
    return config


def test_initial_migration_upgrade_and_downgrade(tmp_path: Path):
    db_path = tmp_path / "test.db"
    config = _alembic_config(db_path)

    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        inspector = inspect(engine)
        assert EXPECTED_TABLES <= set(inspector.get_table_names())
        assert "alembic_version" in inspector.get_table_names()
        student_columns = {column["name"] for column in inspector.get_columns("students")}
        assert {"last_name", "first_name", "middle_name", "group_name"} <= student_columns
        attempt_columns = {column["name"] for column in inspector.get_columns("attempts")}
        assert "state" in attempt_columns
        answer_columns = {column["name"] for column in inspector.get_columns("answers")}
        assert "asked_at" in answer_columns
        unique_columns = {
            tuple(constraint["column_names"])
            for constraint in inspector.get_unique_constraints("students")
        }
        assert ("last_name", "first_name", "middle_name", "group_name") in unique_columns
    finally:
        engine.dispose()

    command.downgrade(config, "base")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        remaining = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert EXPECTED_TABLES.isdisjoint(remaining)
