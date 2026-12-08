from __future__ import annotations

import argparse
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from app.config import Settings, get_settings


def create_backup(settings: Settings, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = output_dir / f"assistant_backup_{stamp}.zip"

    with tempfile.TemporaryDirectory(prefix="assistant_backup_") as tmp:
        snapshot = Path(tmp) / "app.db"
        include_db = settings.db_path.exists()

        if include_db:
            source = sqlite3.connect(str(settings.db_path))
            target = sqlite3.connect(str(snapshot))
            try:
                source.backup(target)
            finally:
                source.close()
                target.close()

        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            if include_db:
                zf.write(snapshot, "db/app.db")

            for folder, prefix in (
                (settings.audio_dir, "audio"),
                (settings.protocols_dir, "protocols"),
                (settings.manuals_dir, "manuals"),
            ):
                if not folder.exists():
                    continue
                for path in sorted(folder.rglob("*")):
                    if path.is_file():
                        zf.write(path, f"{prefix}/{path.relative_to(folder)}")

            settings_file = settings.storage_dir / "settings.json"
            if settings_file.exists():
                zf.write(settings_file, "settings.json")

    return archive


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Резервная копия БД, аудио, протоколов и настроек"
    )
    parser.add_argument(
        "--output",
        default="backups",
        help="каталог для архива (по умолчанию: backups)",
    )
    args = parser.parse_args()

    settings = get_settings()
    settings.ensure_dirs()
    archive = create_backup(settings, Path(args.output).expanduser().resolve())
    print(f"Резервная копия создана: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
