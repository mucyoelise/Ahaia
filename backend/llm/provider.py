"""Provider-agnostic interface over Groq and Gemini's free tiers.

Both are OpenAI-shaped-enough or simple enough that a thin `requests`-based
client is clearer here than pulling in either vendor's SDK. The app never
needs anything beyond "send a system+user prompt, get JSON text back."

Free-tier model choice (see report for why; verified live against the real
Groq API — its model lineup changes over time, so check /openai/v1/models
again if this ever 404s):
  - Groq:   openai/gpt-oss-20b
  - Gemini: gemini-2.0-flash
Override with LLM_MODEL if you want a different model on the same provider.
"""

import os
import time

import requests

from .errors import ProviderRequestError, RateLimitExhaustedError

MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 1.0
REQUEST_TIMEOUT_SECONDS = 30


class LLMProvider:
    name = "base"

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        """Returns the raw text of the model's reply (expected to be JSON —
        parsing/validation happens in llm/service.py, not here)."""
        raise NotImplementedError


def _retry_with_backoff(send_request):
    """Shared 429-handling: respects Retry-After when present, otherwise
    exponential backoff, up to MAX_RETRIES attempts. Never raises anything but
    our own LLMError subclasses, so callers never crash on a flaky provider."""
    last_retry_after = None
    for attempt in range(MAX_RETRIES):
        try:
            response = send_request()
        except requests.RequestException as exc:
            raise ProviderRequestError(str(exc)) from exc

        if response.status_code == 429:
            last_retry_after = response.headers.get("Retry-After")
            if attempt < MAX_RETRIES - 1:
                delay = float(last_retry_after) if last_retry_after else BASE_BACKOFF_SECONDS * (2 ** attempt)
                time.sleep(min(delay, 20))
                continue
            raise RateLimitExhaustedError(f"rate limited after {MAX_RETRIES} attempts")

        if response.status_code >= 400:
            raise ProviderRequestError(f"HTTP {response.status_code}: {response.text[:300]}")

        return response

    raise RateLimitExhaustedError(f"rate limited after {MAX_RETRIES} attempts")


class GroqProvider(LLMProvider):
    name = "groq"
    DEFAULT_MODEL = "openai/gpt-oss-20b"
    API_URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str = None):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        def send():
            return requests.post(
                self.API_URL,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.3,
                    "response_format": {"type": "json_object"},
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        response = _retry_with_backoff(send)
        data = response.json()
        return data["choices"][0]["message"]["content"]


class GeminiProvider(LLMProvider):
    name = "gemini"
    DEFAULT_MODEL = "gemini-2.0-flash"
    API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key: str, model: str = None):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        url = self.API_URL_TEMPLATE.format(model=self.model)

        def send():
            return requests.post(
                url,
                params={"key": self.api_key},
                headers={"Content-Type": "application/json"},
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        response = _retry_with_backoff(send)
        data = response.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]


_PROVIDERS = {"groq": GroqProvider, "gemini": GeminiProvider}


def get_provider():
    """Returns a configured LLMProvider, or None if LLM_PROVIDER/LLM_API_KEY
    aren't set (or name an unknown provider) — the one place that decides
    whether AI features exist at all."""
    name = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    api_key = (os.environ.get("LLM_API_KEY") or "").strip()
    model = (os.environ.get("LLM_MODEL") or "").strip() or None

    if not name or not api_key or name not in _PROVIDERS:
        return None

    return _PROVIDERS[name](api_key, model)
