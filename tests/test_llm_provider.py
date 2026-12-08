from __future__ import annotations

from app.providers.llm import (
    ExternalLLM,
    OllamaLLM,
    normalize_external_base_url,
    normalize_ollama_base_url,
)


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


def test_external_base_url_is_normalized():
    assert (
        normalize_external_base_url("https://api.example.com/v1/chat/completions")
        == "https://api.example.com/v1"
    )

    provider = ExternalLLM(
        "https://api.example.com/v1/chat/completions",
        "key",
        "model",
    )
    assert provider._base_url == "https://api.example.com/v1"
