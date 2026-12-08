from __future__ import annotations

from app.config import Settings
from app.services import ollama_bootstrap as bootstrap


def test_model_present_variants():
    names = ["qwen2.5:7b-instruct", "llama3.1:8b"]
    assert bootstrap._model_present("qwen2.5:7b-instruct", names) is True
    assert bootstrap._model_present("qwen2.5:7b", names) is True
    assert bootstrap._model_present("llama3.1", names) is True
    assert bootstrap._model_present("missing-model", names) is False


def test_background_disabled_for_mock_provider():
    bootstrap.start_background(Settings(llm_provider="mock"))
    state = bootstrap.get_bootstrap_state()
    assert state["status"] == "disabled"
    assert state["enabled"] is False


def test_bootstrap_ready_when_model_already_present(monkeypatch):
    monkeypatch.setattr(
        bootstrap,
        "_fetch_models",
        lambda url: ["qwen2.5:7b-instruct"],
    )

    settings = Settings(
        llm_provider="ollama",
        llm_model="qwen2.5:7b-instruct",
        llm_auto_pull=True,
        llm_auto_start=True,
    )
    bootstrap._bootstrap(settings)

    state = bootstrap.get_bootstrap_state()
    assert state["status"] == "ready"
    assert state["model"] == "qwen2.5:7b-instruct"


def test_bootstrap_reports_error_when_ollama_unreachable_and_start_disabled(
    monkeypatch,
):
    monkeypatch.setattr(bootstrap, "_fetch_models", lambda url: None)

    settings = Settings(
        llm_provider="ollama",
        llm_model="qwen2.5:7b-instruct",
        llm_auto_start=False,
    )
    bootstrap._bootstrap(settings)

    state = bootstrap.get_bootstrap_state()
    assert state["status"] == "error"
    assert "Ollama не запущена" in state["detail"]


def test_ensure_model_does_not_install_without_permission(monkeypatch):
    monkeypatch.setattr(bootstrap, "_fetch_models", lambda url: None)
    monkeypatch.setattr(bootstrap, "_find_ollama_binary", lambda: None)
    monkeypatch.setattr(bootstrap, "_start_ollama", lambda: False)
    monkeypatch.setattr(
        bootstrap,
        "_install_ollama",
        lambda settings: (_ for _ in ()).throw(
            AssertionError("автоустановка не должна вызываться")
        ),
    )

    settings = Settings(
        llm_provider="ollama",
        llm_auto_start=True,
        llm_auto_install=True,
    )
    state = bootstrap.ensure_model(settings, allow_install=False)

    assert state["status"] == "error"
