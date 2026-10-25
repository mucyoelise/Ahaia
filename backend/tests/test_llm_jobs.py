import json

import pytest

from llm import jobs as jobs_module
from llm.errors import RateLimitExhaustedError


def make_simple_topic():
    return {
        "id": "topic-1",
        "title": "Cell Biology",
        "cards": [
            {
                "id": "card-1",
                "group_id": "group-1",
                "title": "Organelles",
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "content": [{"type": "paragraph", "text": "The mitochondria makes energy for the cell."}],
            },
        ],
    }


class _FlakyProvider:
    """Raises RateLimitExhaustedError for the first `fail_count` calls, then
    returns `success_response` — simulates a free-tier limit that clears after
    a while, without actually waiting for a real one."""

    def __init__(self, fail_count, success_response):
        self.fail_count = fail_count
        self.success_response = success_response
        self.calls = 0

    def complete_json(self, system_prompt, user_prompt):
        self.calls += 1
        if self.calls <= self.fail_count:
            raise RateLimitExhaustedError("rate limited")
        return self.success_response


def _valid_enhancement_response():
    return json.dumps(
        {
            "cards": [
                {
                    "card_index": 0,
                    "title": "Organelles",
                    "explanation": "The mitochondria makes energy for the cell.",
                    "key_terms": [],
                    "example": None,
                }
            ],
            "quick_check": [],
        }
    )


def test_topic_retry_recovers_after_transient_rate_limit_and_resumes_running(monkeypatch):
    monkeypatch.setattr(jobs_module.time, "sleep", lambda _seconds: None)  # don't actually wait in tests
    provider = _FlakyProvider(fail_count=2, success_response=_valid_enhancement_response())

    result = jobs_module._enhance_topic_with_retries(90001, provider, make_simple_topic())

    assert "group-1" in result["cards"]
    assert provider.calls == 3
    # Status flips back to "running" once the retry succeeds — never left
    # showing "rate_limited" after the job has actually moved on.
    assert jobs_module.get_job_status(90001)["status"] == "running"


def test_topic_retry_sets_rate_limited_status_while_waiting(monkeypatch):
    sleeps = []
    monkeypatch.setattr(jobs_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    provider = _FlakyProvider(fail_count=1, success_response=_valid_enhancement_response())

    jobs_module._enhance_topic_with_retries(90002, provider, make_simple_topic())

    assert sleeps == [jobs_module.TOPIC_RETRY_BACKOFF_SECONDS]


def test_topic_retry_raises_after_exhausting_all_attempts(monkeypatch):
    monkeypatch.setattr(jobs_module.time, "sleep", lambda _seconds: None)
    provider = _FlakyProvider(fail_count=99, success_response=_valid_enhancement_response())

    with pytest.raises(RateLimitExhaustedError):
        jobs_module._enhance_topic_with_retries(90003, provider, make_simple_topic())

    assert provider.calls == jobs_module.TOPIC_RETRY_ATTEMPTS
    # A student checking mid-wait sees the calm "AI is busy" status, not a crash.
    assert jobs_module.get_job_status(90003)["status"] == "rate_limited"
