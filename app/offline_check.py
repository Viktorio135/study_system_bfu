from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings, get_settings

REMOTE_PATTERN = re.compile(r"https?://|//cdn", re.IGNORECASE)


@dataclass
class CheckResult:
    name: str
    ok: bool
    critical: bool
    detail: str


def scan_remote_assets(directory: Path) -> list[str]:
    hits: list[str] = []
    if not directory.exists():
        return hits

    for pattern in ("*.html", "*.css", "*.js"):
        for path in directory.rglob(pattern):
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if REMOTE_PATTERN.search(text):
                hits.append(str(path))
    return hits


def collect_checks(settings: Settings) -> list[CheckResult]:
    checks: list[CheckResult] = []

    loopback = settings.host in {"127.0.0.1", "localhost", "::1"}
    checks.append(
        CheckResult(
            name="bind loopback",
            ok=loopback,
            critical=True,
            detail=f"host={settings.host}",
        )
    )

    assets_ok = (
        (settings.static_dir / "css" / "style.css").exists()
        and (settings.static_dir / "js" / "app.js").exists()
        and (settings.templates_dir / "base.html").exists()
    )
    checks.append(
        CheckResult(
            name="локальные ассеты",
            ok=assets_ok,
            critical=True,
            detail="CSS/JS/шаблоны на месте" if assets_ok else "не найдены CSS/JS/шаблоны",
        )
    )

    remote = scan_remote_assets(settings.templates_dir) + scan_remote_assets(
        settings.static_dir
    )
    checks.append(
        CheckResult(
            name="без CDN",
            ok=not remote,
            critical=True,
            detail=(
                "внешние ссылки: " + ", ".join(remote)
                if remote
                else "внешних ссылок в шаблонах и статике нет"
            ),
        )
    )

    provider = settings.llm_provider.strip().lower()
    external_on = provider in {"external", "openai"} and settings.allow_external_llm
    checks.append(
        CheckResult(
            name="внешняя LLM",
            ok=not external_on,
            critical=False,
            detail=(
                f"включена ({provider}) — только для предобработки, на защите блокируется"
                if external_on
                else f"выключена (provider={provider})"
            ),
        )
    )

    checks.append(
        CheckResult(
            name="ASR",
            ok=True,
            critical=False,
            detail=f"provider={settings.asr_provider}, model={settings.asr_model}",
        )
    )
    checks.append(
        CheckResult(
            name="эмбеддинги",
            ok=True,
            critical=False,
            detail=(
                f"provider={settings.embedding_provider}, "
                f"model={settings.embedding_model}"
            ),
        )
    )

    db_ok = settings.db_path.exists()
    checks.append(
        CheckResult(
            name="база данных",
            ok=db_ok,
            critical=False,
            detail=str(settings.db_path)
            + ("" if db_ok else " — ещё не создана (запустите приложение)"),
        )
    )

    return checks


def main() -> int:
    settings = get_settings()
    checks = collect_checks(settings)

    for check in checks:
        if check.ok:
            marker = "OK"
        elif check.critical:
            marker = "FAIL"
        else:
            marker = "WARN"
        print(f"[{marker}] {check.name}: {check.detail}")

    critical_failed = [check for check in checks if check.critical and not check.ok]
    if critical_failed:
        print("\nЕсть критические проблемы для офлайн-режима.", file=sys.stderr)
        return 1

    print("\nКритических проблем не найдено.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
