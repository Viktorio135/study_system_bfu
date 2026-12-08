from __future__ import annotations

from app.services.manual_processing import build_chunks, extract_blocks


def test_extract_txt_detects_sections():
    content = (
        "1. Введение\n\n"
        "Алгоритм — это точное предписание исполнителю.\n\n"
        "2. Свойства алгоритма\n\n"
        "Дискретность означает конечное число шагов.\n"
    ).encode("utf-8")

    blocks = extract_blocks("manual.txt", content)
    headings = [block.text for block in blocks if block.heading_level]
    assert "1. Введение" in headings
    assert "2. Свойства алгоритма" in headings

    chunks = build_chunks(blocks)
    assert chunks[0].section == "1. Введение"
    assert any(chunk.heading == "2. Свойства алгоритма" for chunk in chunks)


def test_long_text_splits_into_bounded_chunks():
    paragraph = ("Дискретность означает конечное число шагов. " * 60).strip()
    content = ("1. Теория\n\n" + paragraph).encode("utf-8")

    blocks = extract_blocks("manual.txt", content)
    chunks = build_chunks(blocks, max_chars=500)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 510 for chunk in chunks)
    assert all(chunk.section == "1. Теория" for chunk in chunks)
