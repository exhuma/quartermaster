"""
Optional, pluggable LLM backends for ``resolve_kits``.

When configured, an LLM reranks the kits hybrid retrieval found for a task
(:func:`app.retrieval.rerank`), returning strict JSON. Two backends sit
behind one protocol: an OpenAI-compatible HTTP endpoint (covering
Ollama/vLLM/llama.cpp and cloud) and the Anthropic Messages API. The factory
:func:`get_llm_backend` returns ``None`` when the LLM is unconfigured, and
every failure mode (network, timeout, malformed output) raises
:class:`LLMError`, on which the caller keeps the retrieval order — the LLM
can never break resolution.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)

_ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"
_MAX_TOKENS = 512


class LLMError(Exception):
    """Raised for any LLM call failure (network, timeout, bad output)."""


class LLMBackend(Protocol):
    """A JSON-returning LLM backend."""

    name: str

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        """Return the model's response parsed as a JSON object."""
        ...


def _coerce_json_object(raw: Any) -> dict:
    """Parse *raw* (str or object) into a JSON object or raise LLMError."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise LLMError(f"model did not return valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise LLMError("model JSON was not an object")
    return raw


class OpenAICompatBackend:
    """OpenAI-compatible ``/chat/completions`` backend."""

    name = "openai"

    def __init__(
        self, *, base_url: str, model: str, api_key: str | None
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        try:
            response = httpx.request(
                "POST",
                self._url,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"unexpected LLM response shape: {exc}") from exc
        return _coerce_json_object(content)


class AnthropicBackend:
    """Anthropic Messages API backend."""

    name = "anthropic"

    def __init__(self, *, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "max_tokens": _MAX_TOKENS,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        try:
            response = httpx.request(
                "POST",
                _ANTHROPIC_URL,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            text = response.json()["content"][0]["text"]
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"unexpected LLM response shape: {exc}") from exc
        return _coerce_json_object(text)


def get_llm_backend(settings: Any) -> LLMBackend | None:
    """
    Return a configured LLM backend, or ``None`` when the LLM is disabled.

    OpenAI-compatible needs ``llm_base_url`` + ``llm_model``; Anthropic needs
    ``llm_api_key`` + ``llm_model``. Anything else (including an unknown
    provider) disables the LLM layer.
    """
    provider = (getattr(settings, "llm_provider", None) or "").strip().lower()
    if provider == "openai":
        if settings.llm_base_url and settings.llm_model:
            return OpenAICompatBackend(
                base_url=settings.llm_base_url,
                model=settings.llm_model,
                api_key=settings.llm_api_key,
            )
        return None
    if provider == "anthropic":
        if settings.llm_api_key and settings.llm_model:
            return AnthropicBackend(
                api_key=settings.llm_api_key, model=settings.llm_model
            )
        return None
    return None


__all__ = [
    "AnthropicBackend",
    "LLMBackend",
    "LLMError",
    "OpenAICompatBackend",
    "get_llm_backend",
]
