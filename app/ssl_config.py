from __future__ import annotations

import os
import platform
from pathlib import Path


def configure_ssl_certificates(custom_bundle: str = "") -> None:
    """Настраивает доверие к HTTPS для загрузки моделей.

    Явно заданный пользователем bundle имеет приоритет. На macOS/Windows
    встроенный HTTP-клиент HuggingFace использует системное хранилище
    (truststore), поэтому сторонние переменные SSL_CERT_FILE/SSL_CERT_DIR
    могут его ломать — их нужно убрать. На Linux используется certifi.
    """
    bundle = custom_bundle.strip()

    if bundle:
        if Path(bundle).is_file():
            for variable in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
                os.environ[variable] = bundle
        return

    if platform.system() in {"Darwin", "Windows"}:
        for variable in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
            os.environ.pop(variable, None)
        return

    try:
        import certifi
    except ImportError:
        return

    cafile = certifi.where()
    if not cafile or not Path(cafile).is_file():
        return

    for variable in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        os.environ[variable] = cafile
