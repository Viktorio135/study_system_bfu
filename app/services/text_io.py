from __future__ import annotations

import csv
import io

MAX_UPLOAD_SIZE = 10 * 1024 * 1024


class TextDecodeError(Exception):
    pass


def decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise TextDecodeError(
        "Не удалось определить кодировку (ожидается UTF-8 или Windows-1251)"
    )


def csv_dialect(text: str):
    sample = text[:4096]
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        first_line = sample.splitlines()[0] if sample.splitlines() else ""
        counts = {
            ";": first_line.count(";"),
            ",": first_line.count(","),
            "\t": first_line.count("\t"),
        }
        delimiter = max(counts, key=counts.get)

        class _Fallback(csv.excel):
            pass

        _Fallback.delimiter = delimiter
        return _Fallback


def read_csv_rows(content: bytes) -> list[list[str]]:
    text = decode_text(content)
    if not text.strip():
        return []
    return [list(row) for row in csv.reader(io.StringIO(text), csv_dialect(text))]
