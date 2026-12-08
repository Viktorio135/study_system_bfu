from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import Settings
from app.providers.deterministic import (
    synthesize_answer_analysis,
    synthesize_questions,
)

logger = logging.getLogger(__name__)


class LLMError(Exception):
    pass


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    task: str = "questions"
    count: int = 3
    context: str = ""
    question: str = ""
    answer: str = ""
    reference_answer: str | None = None
    criteria: dict | None = None


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, request: LLMRequest) -> str: ...


def normalize_ollama_base_url(url: str) -> str:
    base = (url or "").strip().rstrip("/")
    for suffix in ("/api/tags", "/api/chat", "/api"):
        if base.endswith(suffix):
            base = base[: -len(suffix)].rstrip("/")
            break
    return base


def normalize_external_base_url(url: str) -> str:
    base = (url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if base.endswith(suffix):
            base = base[: -len(suffix)].rstrip("/")
            break
    return base


class MockLLM:
    name = "mock"

    def __init__(self, model: str = "mock-deterministic"):
        self.model = model

    def complete(self, request: LLMRequest) -> str:
        if request.task == "answer_analysis":
            analysis = synthesize_answer_analysis(
                request.question,
                request.answer,
                request.reference_answer,
                request.criteria or {},
                request.context,
            )
            return json.dumps(analysis, ensure_ascii=False)

        return json.dumps(
            synthesize_questions(request.context, request.count),
            ensure_ascii=False,
        )


class OllamaLLM:
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        temperature: float = 0.2,
    ):
        self._base_url = normalize_ollama_base_url(base_url)
        self.model = model
        self._timeout = timeout
        self._temperature = temperature

    def complete(self, request: LLMRequest) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "stream": False,
            "format": "json",
            "options": {"temperature": self._temperature},
        }

        try:
            response = httpx.post(
                f"{self._base_url}/api/chat",
                json=payload,
                timeout=self._timeout,
            )
            response.raise_for_status()
            data = response.json()
            content = data["message"]["content"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise LLMError(f"Ollama недоступна или вернула ошибку: {exc}") from exc

        if not isinstance(content, str):
            raise LLMError("Ollama вернула ответ неожиданного формата")
        return content


class ExternalLLM:
    name = "external"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
        temperature: float = 0.2,
    ):
        self._base_url = normalize_external_base_url(base_url)
        self._api_key = api_key
        self.model = model
        self._timeout = timeout
        self._temperature = temperature

    def complete(self, request: LLMRequest) -> str:
        if not self._api_key:
            raise LLMError("Не задан API-ключ внешней LLM")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "temperature": self._temperature,
            "response_format": {"type": "json_object"},
        }

        try:
            response = httpx.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout,
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"Внешняя LLM вернула ошибку: {exc}") from exc

        if not isinstance(content, str):
            raise LLMError("Внешняя LLM вернула ответ неожиданного формата")
        return content


def create_llm_provider(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.strip().lower()

    if provider == "mock":
        return MockLLM()
    if provider == "ollama":
        return OllamaLLM(
            settings.llm_base_url,
            settings.llm_model,
            timeout=settings.llm_timeout,
            temperature=settings.llm_temperature,
        )
    if provider in {"external", "openai"}:
        return ExternalLLM(
            settings.llm_base_url,
            settings.llm_api_key,
            settings.llm_model,
            timeout=settings.llm_timeout,
            temperature=settings.llm_temperature,
        )

    raise LLMError(f"Неизвестный провайдер LLM: {settings.llm_provider}")
