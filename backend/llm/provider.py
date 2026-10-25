"""Provider-agnostic interface over Groq and Gemini's free tiers.

Both are OpenAI-shaped-enough or simple enough that a thin `requests`-based
client is clearer here than pulling in either vendor's SDK. The app never
needs anything beyond "send a system+user prompt, get JSON text back."

Free-tier model choice (see report for the full reasoning):
  - Groq:   openai/gpt-oss-20b, reasoning_effort="low"
            (fallback chain: openai/gpt-oss-120b -> allam-2-7b)
  - Gemini: gemini-2.0-flash
Override with LLM_MODEL (primary) and LLM_FALLBACK_MODELS (comma-separated,
tried in order if the primary 404s or its rate limit is exhausted).

Every Groq model on the free tier we could find is a *reasoning* model except
allam-2-7b — reasoning models burn extra "thinking" tokens before answering,
which is what exhausted the per-minute token limit after only ~3 calls.
reasoning_effort="low" cuts that overhead roughly 3x in testing (See report).
allam-2-7b doesn't support reasoning_effort at all (Groq 400s if you send it),
so we only attach the parameter for models that are actually reasoning models.
"""

import os
import time

import requests

from .errors import LLMError, ProviderRequestError, RateLimitExhaustedError

MAX_RETRIES_FINAL_MODEL = 3  # the last model in the chain gets the full retry budget
MAX_RETRIES_FALLBACK_MODEL = 1  # earlier models fail fast so we reach a working one sooner
BASE_BACKOFF_SECONDS = 1.0
REQUEST_TIMEOUT_SECONDS = 30

# Reasoning models accept (and should get) reasoning_effort="low" to cut token
# overhead; non-reasoning models (allam-2-7b) 400 if you send it at all.
_REASONING_MODEL_MARKERS = ("gpt-oss", "qwen")


def _is_reasoning_model(model: str) -> bool:
    lowered = model.lower()
    return any(marker in lowered for marker in _REASONING_MODEL_MARKERS)


class ModelUnavailableError(LLMError):
    """This specific model 404s (renamed/decommissioned) — try the next one."""


class LLMProvider:
    name = "base"

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        """Returns the raw text of the model's reply (expected to be JSON —
        parsing/validation happens in llm/service.py, not here)."""
        raise NotImplementedError


def _send_with_retries(send_request, max_retries: int):
    """Shared 429-handling: respects Retry-After when present, otherwise
    exponential backoff, up to max_retries attempts. A 404 fails immediately
    (no point retrying a model that doesn't exist) so the caller can fail over
    to the next model right away. Never raises anything but our own LLMError
    subclasses, so callers never crash on a flaky provider."""
    for attempt in range(max_retries):
        try:
            response = send_request()
        except requests.RequestException as exc:
            raise ProviderRequestError(str(exc)) from exc

        if response.status_code == 404:
            raise ModelUnavailableError(f"model not found: {response.text[:200]}")

        if response.status_code == 429:
            if attempt < max_retries - 1:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else BASE_BACKOFF_SECONDS * (2 ** attempt)
                time.sleep(min(delay, 20))
                continue
            raise RateLimitExhaustedError(f"rate limited after {max_retries} attempt(s)")

        if response.status_code >= 500:
            if attempt < max_retries - 1:
                time.sleep(BASE_BACKOFF_SECONDS * (2 ** attempt))
                continue
            raise ProviderRequestError(f"HTTP {response.status_code}: {response.text[:300]}")

        if response.status_code >= 400:
            # A real request problem (bad auth, bad payload) affects every model
            # identically — failing over to another model would not help.
            raise ProviderRequestError(f"HTTP {response.status_code}: {response.text[:300]}")

        return response

    raise RateLimitExhaustedError(f"rate limited after {max_retries} attempt(s)")


def _complete_with_fallback_chain(models: list, build_request):
    """Tries each model in order. 404/429/5xx on a non-final model moves on to
    the next one (with a smaller retry budget, so we reach a working model
    quickly); the final model gets the full retry budget since there's nowhere
    left to fall back to."""
    last_error = None
    for index, model in enumerate(models):
        is_final = index == len(models) - 1
        max_retries = MAX_RETRIES_FINAL_MODEL if is_final else MAX_RETRIES_FALLBACK_MODEL
        try:
            response = _send_with_retries(lambda: build_request(model), max_retries)
            return model, response
        except (ModelUnavailableError, RateLimitExhaustedError, ProviderRequestError) as exc:
            last_error = exc
            continue
    raise last_error


class GroqProvider(LLMProvider):
    name = "groq"
    DEFAULT_MODEL = "openai/gpt-oss-20b"
    DEFAULT_FALLBACK_MODELS = ["openai/gpt-oss-120b", "allam-2-7b"]
    DEFAULT_REASONING_EFFORT = "low"
    API_URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str = None, fallback_models: list = None):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.fallback_models = fallback_models if fallback_models is not None else self.DEFAULT_FALLBACK_MODELS
        self.models = [self.model] + [m for m in self.fallback_models if m != self.model]

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        def build_request(model):
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
            }
            if _is_reasoning_model(model):
                payload["reasoning_effort"] = self.DEFAULT_REASONING_EFFORT
            return requests.post(
                self.API_URL,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        _model_used, response = _complete_with_fallback_chain(self.models, build_request)
        data = response.json()
        return data["choices"][0]["message"]["content"]


class GeminiProvider(LLMProvider):
    name = "gemini"
    DEFAULT_MODEL = "gemini-2.0-flash"
    DEFAULT_FALLBACK_MODELS = []
    API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key: str, model: str = None, fallback_models: list = None):
        self.api_key = api_key
        self.model = model or self.DEFAULT_MODEL
        self.fallback_models = fallback_models if fallback_models is not None else self.DEFAULT_FALLBACK_MODELS
        self.models = [self.model] + [m for m in self.fallback_models if m != self.model]

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        def build_request(model):
            url = self.API_URL_TEMPLATE.format(model=model)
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

        _model_used, response = _complete_with_fallback_chain(self.models, build_request)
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
    fallback_raw = os.environ.get("LLM_FALLBACK_MODELS")
    fallback_models = [m.strip() for m in fallback_raw.split(",") if m.strip()] if fallback_raw is not None else None

    if not name or not api_key or name not in _PROVIDERS:
        return None

    return _PROVIDERS[name](api_key, model, fallback_models)
