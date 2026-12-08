from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import models  # noqa: F401
from app.db.base import Base, get_db
from app.db.models import Lab, Student
from app.main import app


@pytest.fixture()
def engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


@pytest.fixture()
def storage_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        storage_dir=tmp_path / "storage",
        asr_provider="mock",
        tts_provider="browser",
        llm_provider="mock",
        embedding_provider="hashing",
        embedding_dim=512,
        allow_external_llm=False,
    )
    settings.ensure_dirs()
    return settings


@pytest.fixture()
def client(session: Session, storage_settings: Settings) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_settings] = lambda: storage_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def student(session: Session) -> Student:
    student = Student(
        last_name="Иванов",
        first_name="Иван",
        middle_name="Иванович",
        group_name="ИУ7-11Б",
    )
    session.add(student)
    session.commit()
    return student


@pytest.fixture()
def lab(session: Session) -> Lab:
    lab = Lab(number=1, title="Основы алгоритмизации")
    session.add(lab)
    session.commit()
    return lab
