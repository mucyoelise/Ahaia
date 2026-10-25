class LLMError(Exception):
    """Base for all LLM-layer failures. Every caller must be able to catch this
    and fall back to the original (non-AI) card — the AI layer must never be
    able to break studying."""


class ProviderNotConfigured(LLMError):
    """No LLM_PROVIDER/LLM_API_KEY set — the app runs with AI features hidden."""


class RateLimitExhaustedError(LLMError):
    """The provider kept returning 429 after all retries."""


class ProviderRequestError(LLMError):
    """The provider returned a non-429 error, or the request/transport failed."""
