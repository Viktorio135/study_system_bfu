from __future__ import annotations

from app.providers.llm import OllamaLLM, normalize_ollama_base_url


def test_ollama_base_url_is_normalized():
    assert (
        normalize_ollama_base_url("http://127.0.0.1:11434/api/tags")
        == "http://127.0.0.1:11434"
    )
    assert (
        normalize_ollama_base_url("http://127.0.0.1:11434/api/")
        == "http://127.0.0.1:11434"
    )
    assert (
        normalize_ollama_base_url("http://127.0.0.1:11434/")
        == "http://127.0.0.1:11434"
    )

    provider = OllamaLLM("http://127.0.0.1:11434/api/tags", "qwen")
    assert provider._base_url == "http://127.0.0.1:11434"
