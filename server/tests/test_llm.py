"""
Tests for the optional, pluggable LLM backends.

Backend selection is exercised offline; the HTTP-shaped tests monkeypatch
``httpx`` to confirm the OpenAI-compatible backend parses content and maps
errors.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.llm import (
    AnthropicBackend,
    LLMError,
    OpenAICompatBackend,
    get_llm_backend,
)


def _settings(**kw):
    base = {
        "llm_provider": None,
        "llm_base_url": None,
        "llm_model": None,
        "llm_api_key": None,
        "llm_timeout_seconds": 5.0,
    }
    base.update(kw)
    return type("S", (), base)()


# ---------------------------------------------------------------------------
# Backend selection
# ---------------------------------------------------------------------------


def test_get_llm_backend_disabled_by_default() -> None:
    assert get_llm_backend(_settings()) is None


def test_get_llm_backend_openai_requires_base_url_and_model() -> None:
    assert get_llm_backend(_settings(llm_provider="openai")) is None
    backend = get_llm_backend(
        _settings(
            llm_provider="openai",
            llm_base_url="http://localhost:11434/v1",
            llm_model="llama3",
        )
    )
    assert isinstance(backend, OpenAICompatBackend)


def test_get_llm_backend_anthropic_requires_key_and_model() -> None:
    assert get_llm_backend(_settings(llm_provider="anthropic")) is None
    backend = get_llm_backend(
        _settings(
            llm_provider="anthropic",
            llm_api_key="sk-test",
            llm_model="claude-haiku-4-5-20251001",
        )
    )
    assert isinstance(backend, AnthropicBackend)


def test_get_llm_backend_unknown_provider_is_none() -> None:
    assert get_llm_backend(_settings(llm_provider="weird")) is None


# ---------------------------------------------------------------------------
# OpenAI-compatible HTTP backend (httpx monkeypatched)
# ---------------------------------------------------------------------------


def test_openai_backend_parses_content(monkeypatch) -> None:
    captured = {}

    def _fake_request(method, url, **kwargs):
        captured["url"] = url
        body = {
            "choices": [
                {"message": {"content": json.dumps({"frameworks": ["vue"]})}}
            ]
        }
        return httpx.Response(
            200, json=body, request=httpx.Request(method, url)
        )

    monkeypatch.setattr(httpx, "request", _fake_request)
    backend = OpenAICompatBackend(
        base_url="http://localhost:11434/v1", model="llama3", api_key="x"
    )
    data = backend.complete_json(system="s", user="u", timeout=5.0)
    assert data == {"frameworks": ["vue"]}
    assert captured["url"].endswith("/chat/completions")


def test_openai_backend_maps_http_error(monkeypatch) -> None:
    def _fake_request(method, url, **kwargs):
        return httpx.Response(
            500, text="boom", request=httpx.Request(method, url)
        )

    monkeypatch.setattr(httpx, "request", _fake_request)
    backend = OpenAICompatBackend(
        base_url="http://localhost/v1", model="m", api_key=None
    )
    with pytest.raises(LLMError):
        backend.complete_json(system="s", user="u", timeout=1.0)


def test_openai_backend_maps_bad_json(monkeypatch) -> None:
    def _fake_request(method, url, **kwargs):
        body = {"choices": [{"message": {"content": "not json"}}]}
        return httpx.Response(
            200, json=body, request=httpx.Request(method, url)
        )

    monkeypatch.setattr(httpx, "request", _fake_request)
    backend = OpenAICompatBackend(
        base_url="http://localhost/v1", model="m", api_key=None
    )
    with pytest.raises(LLMError):
        backend.complete_json(system="s", user="u", timeout=1.0)
