from __future__ import annotations

import sys
from pathlib import Path

from app.config import get_settings
from app.services.app_settings import effective_settings


def _cache_ready(model: str) -> bool:
    cache = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / f"models--Systran--faster-whisper-{model}"
    )
    snapshots = cache / "snapshots"
    if not snapshots.is_dir():
        return False

    for snapshot in snapshots.iterdir():
        if (snapshot / "model.bin").exists() and (snapshot / "config.json").exists():
            return True
    return False


def main() -> int:
    settings = effective_settings(get_settings())
    provider = settings.asr_provider.strip().lower()

    if provider not in {"faster_whisper", "faster-whisper", "whisper"}:
        print("ASR-провайдер не faster_whisper — модель не требуется.")
        return 0

    model = settings.asr_model.strip()
    local_path = Path(model).expanduser()
    if local_path.is_dir():
        print(f"Использую локальную ASR-модель: {local_path}")
        return 0

    if "/" not in model and _cache_ready(model):
        print(f"ASR-модель {model} уже в кэше.")
        return 0

    print(f"Скачиваю ASR-модель {model} (это может занять несколько минут)...")

    try:
        from faster_whisper import WhisperModel

        WhisperModel(
            model,
            device=settings.asr_device,
            compute_type=settings.asr_compute_type,
        )
    except Exception as exc:
        message = str(exc)
        hint = ""
        if "CERTIFICATE_VERIFY_FAILED" in message:
            hint = (
                " Проверьте сертификаты (Install Certificates.command) "
                "или задайте SSL_CERT_FILE/ASSISTANT_SSL_CERT_FILE."
            )
        print(f"Не удалось подготовить ASR: {message}{hint}", file=sys.stderr)
        return 1

    print("ASR-модель готова.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
