from __future__ import annotations

import os
import platform

import httpx

from app.config import get_settings
from app.ssl_config import configure_ssl_certificates


def _attempt(label: str, request) -> bool:
    try:
        status = request()
        print(f"{label}: HTTP {status}")
        return True
    except Exception as exc:
        print(f"{label}: {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    settings = get_settings()
    configure_ssl_certificates(settings.ssl_cert_file)

    print("Платформа:", platform.system())
    print("SSL_CERT_FILE:", os.environ.get("SSL_CERT_FILE"))
    print("SSL_CERT_DIR:", os.environ.get("SSL_CERT_DIR"))

    results = [
        _attempt(
            "httpx (certifi)",
            lambda: httpx.get("https://huggingface.co", timeout=15).status_code,
        )
    ]

    try:
        import httpx2

        results.append(
            _attempt(
                "httpx2 (как HuggingFace)",
                lambda: httpx2.get("https://huggingface.co", timeout=15).status_code,
            )
        )

        if platform.system() in {"Darwin", "Windows"}:
            results.append(
                _attempt(
                    "httpx2 (системное хранилище)",
                    lambda: httpx2.get(
                        "https://huggingface.co",
                        timeout=15,
                        trust_env=False,
                    ).status_code,
                )
            )
    except ImportError:
        print("httpx2: не установлен")

    if any(results):
        print("Итог: HTTPS-доступ есть, можно скачивать модель.")
        return 0

    print(
        "Итог: HTTPS-доступ не работает. Нужен корпоративный CA-бандл "
        "(ASSISTANT_SSL_CERT_FILE) или отключение TLS-инспекции."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
