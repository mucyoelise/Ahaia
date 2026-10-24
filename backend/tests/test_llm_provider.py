import json
from unittest.mock import MagicMock, patch

import pytest

from llm import provider as provider_module
from llm.errors import ProviderRequestError, RateLimitExhaustedError
from llm.provider import GeminiProvider, GroqProvider, get_provider


def _groq_response(status_code, content=None):
    response = MagicMock()
    response.status_code = status_code
    response.headers = {}
    response.text = "rate limited" if status_code == 429 else ""
    if content is not None:
        response.json.return_value = {"choices": [{"message": {"content": content}}]}
    return response


# ---------------------------------------------------------------------------
# provider not configured
# ---------------------------------------------------------------------------


def test_get_provider_returns_none_when_unset(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert get_provider() is None


def test_get_provider_returns_none_without_api_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert get_provider() is None


def test_get_provider_returns_none_for_unknown_provider_name(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "not-a-real-provider")
    monkeypatch.setenv("LLM_API_KEY", "some-key")
    assert get_provider() is None


def test_get_provider_returns_groq_instance(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "fake-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    result = get_provider()
    assert isinstance(result, GroqProvider)
    assert result.model == GroqProvider.DEFAULT_MODEL


def test_get_provider_returns_gemini_instance(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "fake-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    result = get_provider()
    assert isinstance(result, GeminiProvider)


def test_llm_model_env_overrides_default(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "fake-key")
    monkeypatch.setenv("LLM_MODEL", "some-other-model")
    result = get_provider()
    assert result.model == "some-other-model"


# ---------------------------------------------------------------------------
# 429 retry with backoff, never crashing
# ---------------------------------------------------------------------------


def test_retries_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr(provider_module.time, "sleep", lambda _seconds: None)  # don't actually wait in tests
    responses = [_groq_response(429), _groq_response(429), _groq_response(200, content='{"ok": true}')]
    with patch.object(provider_module.requests, "post", side_effect=responses) as mock_post:
        client = GroqProvider(api_key="fake-key")
        result = client.complete_json("system", "user")

    assert result == '{"ok": true}'
    assert mock_post.call_count == 3


def test_exhausts_retries_and_raises_rate_limit_error(monkeypatch):
    monkeypatch.setattr(provider_module.time, "sleep", lambda _seconds: None)
    responses = [_groq_response(429), _groq_response(429), _groq_response(429)]
    with patch.object(provider_module.requests, "post", side_effect=responses):
        client = GroqProvider(api_key="fake-key")
        with pytest.raises(RateLimitExhaustedError):
            client.complete_json("system", "user")


def test_retry_after_header_is_respected(monkeypatch):
    sleeps = []
    monkeypatch.setattr(provider_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    first = _groq_response(429)
    first.headers = {"Retry-After": "7"}
    responses = [first, _groq_response(200, content="{}")]
    with patch.object(provider_module.requests, "post", side_effect=responses):
        client = GroqProvider(api_key="fake-key")
        client.complete_json("system", "user")

    assert sleeps == [7.0]


def test_non_429_error_raises_provider_request_error():
    responses = [_groq_response(500)]
    with patch.object(provider_module.requests, "post", side_effect=responses):
        client = GroqProvider(api_key="fake-key")
        with pytest.raises(ProviderRequestError):
            client.complete_json("system", "user")


def test_network_failure_raises_provider_request_error():
    with patch.object(provider_module.requests, "post", side_effect=provider_module.requests.ConnectionError("boom")):
        client = GroqProvider(api_key="fake-key")
        with pytest.raises(ProviderRequestError):
            client.complete_json("system", "user")


def test_gemini_parses_response_shape():
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
    with patch.object(provider_module.requests, "post", return_value=response):
        client = GeminiProvider(api_key="fake-key")
        result = client.complete_json("system", "user")
    assert result == '{"ok": true}'
