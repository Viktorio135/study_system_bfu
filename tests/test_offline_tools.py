from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

from app.backup import create_backup
from app.config import Settings
from app.offline_check import collect_checks, scan_remote_assets


def test_offline_checks_pass_for_mock_setup(storage_settings):
    settings = storage_settings.model_copy(update={"host": "127.0.0.1"})
    checks = collect_checks(settings)
    critical = [check for check in checks if check.critical]
    assert critical
    assert all(check.ok for check in critical)


def test_remote_asset_scan(tmp_path: Path):
    (tmp_path / "ok.css").write_text("body { color: #000; }", encoding="utf-8")
    assert scan_remote_assets(tmp_path) == []

    (tmp_path / "bad.js").write_text(
        "fetch('https://cdn.example.com/lib.js')", encoding="utf-8"
    )
    assert scan_remote_assets(tmp_path) == [str(tmp_path / "bad.js")]


def test_backup_contains_database_audio_and_protocols(tmp_path: Path):
    settings = Settings(storage_dir=tmp_path / "storage")
    settings.ensure_dirs()

    connection = sqlite3.connect(str(settings.db_path))
    connection.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()

    (settings.audio_dir / "attempt_1").mkdir(parents=True, exist_ok=True)
    (settings.audio_dir / "attempt_1" / "full.wav").write_bytes(b"RIFF")
    (settings.protocols_dir / "attempt_1.txt").write_text(
        "protocol", encoding="utf-8"
    )
    (settings.manuals_dir / "manual.txt").write_text("manual", encoding="utf-8")
    (settings.storage_dir / "settings.json").write_text("{}", encoding="utf-8")

    archive = create_backup(settings, tmp_path / "backups")
    assert archive.exists()

    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())

    assert "db/app.db" in names
    assert "audio/attempt_1/full.wav" in names
    assert "protocols/attempt_1.txt" in names
    assert "manuals/manual.txt" in names
    assert "settings.json" in names
