import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ["DB_PATH"] = _tmp_db_path

import app as flask_app_module  # noqa: E402
from llm import jobs as jobs_module  # noqa: E402
from tests.ai_fakes import answer_check, is_answer_check  # noqa: E402

flask_app_module.app.config["TESTING"] = True


SAMPLE_TOPICS = [
    {
        "id": "topic-1",
        "title": "Cell Biology",
        "order": 1,
        "cards": [
            {
                "id": "card-1",
                "topic_id": "topic-1",
                "title": "Organelles",
                "order": 1,
                "content": [{"type": "paragraph", "text": "The mitochondria is the powerhouse of the cell."}],
                "source": {"page": 1},
                "word_count": 7,
                "estimated_read_seconds": 5,
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "group_id": "card-group-1",
            }
        ],
    }
]


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _register_and_save(client, email):
    response = client.post("/auth/register", json={"email": email, "password": "testpass123"})
    token = response.get_json()["token"]
    save = client.post(
        "/api/documents",
        json={
            "title": "Cell Biology",
            "source_type": "pdf",
            "layout": "document",
            "content_hash": f"hash-{email}",
            "topics": SAMPLE_TOPICS,
            "warnings": [],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return token, save.get_json()["document"]["id"]


# ---------------------------------------------------------------------------
# AI availability / provider not configured
# ---------------------------------------------------------------------------


def test_ai_status_reflects_no_provider_configured(client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "get_provider", lambda: None)
    response = client.get("/api/ai/status")
    assert response.get_json() == {"available": False}


def test_ai_status_reflects_provider_configured(client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "get_provider", lambda: object())
    response = client.get("/api/ai/status")
    assert response.get_json() == {"available": True}


# ---------------------------------------------------------------------------
# Consent / settings
# ---------------------------------------------------------------------------


def test_settings_default_to_no_consent_decided(client):
    token, _ = _register_and_save(client, "consent1@example.com")
    response = client.get("/api/me/settings", headers={"Authorization": f"Bearer {token}"})
    assert response.get_json() == {"ai_consent": None}


def test_settings_roundtrip(client):
    token, _ = _register_and_save(client, "consent2@example.com")
    update = client.patch(
        "/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert update.status_code == 200
    assert update.get_json() == {"ai_consent": "accepted"}

    fetched = client.get("/api/me/settings", headers={"Authorization": f"Bearer {token}"})
    assert fetched.get_json() == {"ai_consent": "accepted"}


def test_invalid_consent_value_rejected(client):
    token, _ = _register_and_save(client, "consent3@example.com")
    response = client.patch(
        "/api/me/settings", json={"ai_consent": "maybe"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Enhancement requires consent; nothing is sent to the AI without it
# ---------------------------------------------------------------------------


def test_enhance_without_consent_is_rejected(client, monkeypatch):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: object())
    token, document_id = _register_and_save(client, "noconsent@example.com")

    response = client.post(f"/api/documents/{document_id}/enhance", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "ai_consent_required"


def test_enhance_with_consent_but_no_provider_reports_disabled(client, monkeypatch):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: None)
    token, document_id = _register_and_save(client, "disabled@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})

    response = client.post(f"/api/documents/{document_id}/enhance", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.get_json()["status"] == "disabled"


def test_enhance_other_users_document_is_rejected(client, monkeypatch):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: object())
    _, document_id = _register_and_save(client, "owner2@example.com")
    other_token, _ = _register_and_save(client, "intruder2@example.com")

    response = client.post(f"/api/documents/{document_id}/enhance", headers={"Authorization": f"Bearer {other_token}"})
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Enhancement job, run synchronously (not via a background thread) so the
# test is deterministic, exercising the real save/merge/caching path.
# ---------------------------------------------------------------------------


class _FakeJobProvider:
    def __init__(self):
        self.calls = 0

    def complete_json(self, system_prompt, user_prompt):
        self.calls += 1
        if is_answer_check(system_prompt):
            return answer_check(user_prompt, [
                {"question": "What do mitochondria do?", "options": ["Make energy", "Store water"], "correct_index": 0}
            ])
        return json.dumps(
            {
                "cards": [
                    {
                        "card_index": 0,
                        "title": "Organelles",
                        "explanation": "Mitochondria make energy for the cell.",
                        "key_terms": [{"term": "mitochondria", "definition": "makes energy"}],
                        "example": None,
                    }
                ],
                "quick_check": [
                    {
                        "question": "What do mitochondria do?",
                        "options": ["Make energy", "Store water"],
                        "correct_index": 0,
                        "explanation": "They produce energy.",
                        "card_index": 0,
                        "other_options_are_clearly_wrong": True,
                    }
                ],
            }
        )


def test_enhancement_job_updates_document_and_is_cached(client):
    token, document_id = _register_and_save(client, "jobrun@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})

    fake_provider = _FakeJobProvider()
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, fake_provider)

    status = jobs_module.get_job_status(document_id)
    assert status == {"status": "done", "total_topics": 1, "completed_topics": 1}

    detail = client.get(f"/api/documents/{document_id}", headers={"Authorization": f"Bearer {token}"}).get_json()
    # The simplified text is packed into its own cards; the original cards stay as
    # they were (shown when the learner switches to the lecturer's original).
    assert detail["topics"][0]["cards"][0]["enhanced"] is None
    card = detail["topics"][0]["simplified_cards"][0]
    assert card["enhanced"]["title"] == "Organelles"
    assert card["enhanced"]["key_terms"] == [{"term": "mitochondria", "definition": "makes energy"}]
    assert detail["topics"][0]["quick_check"][0]["question"] == "What do mitochondria do?"

    # Running the job again should skip the already-enhanced topic (cache hit) —
    # no extra provider calls.
    calls_before = fake_provider.calls
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, fake_provider)
    assert fake_provider.calls == calls_before


# ---------------------------------------------------------------------------
# Quiz-answer persistence: survives a reload, server checks correctness itself
# ---------------------------------------------------------------------------


def _save_quiz_answer(client, token, document_id, topic_id="topic-1", question_index=0, selected_index=0):
    return client.patch(
        f"/api/documents/{document_id}/quiz-answers",
        json={"topic_id": topic_id, "question_index": question_index, "selected_index": selected_index},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_quiz_answer_is_saved_and_survives_reload(client):
    token, document_id = _register_and_save(client, "quizsave@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())

    response = _save_quiz_answer(client, token, document_id, selected_index=0)
    assert response.status_code == 200
    assert response.get_json() == {
        "selected_index": 0,
        "correct": True,
        "correct_index": 0,
        "explanation": "They produce energy.",
    }

    # "Reload" is just fetching the document detail again — a fresh request,
    # no in-memory state carried over.
    detail = client.get(f"/api/documents/{document_id}", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert detail["quiz_results"]["topic-1"]["0"]["selected_index"] == 0
    assert detail["quiz_results"]["topic-1"]["0"]["correct"] is True


def test_quiz_answer_reports_incorrect_without_trusting_the_client(client):
    token, document_id = _register_and_save(client, "quizwrong@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())

    response = _save_quiz_answer(client, token, document_id, selected_index=1)  # "Store water" — wrong
    assert response.status_code == 200
    assert response.get_json()["correct"] is False
    assert response.get_json()["correct_index"] == 0


def test_quiz_answer_can_be_changed_and_keeps_latest(client):
    token, document_id = _register_and_save(client, "quizchange@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())

    _save_quiz_answer(client, token, document_id, selected_index=1)
    second = _save_quiz_answer(client, token, document_id, selected_index=0)
    assert second.get_json()["correct"] is True

    detail = client.get(f"/api/documents/{document_id}", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert detail["quiz_results"]["topic-1"]["0"]["selected_index"] == 0


def test_quiz_answer_for_nonexistent_question_is_rejected(client):
    token, document_id = _register_and_save(client, "quizbad@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())

    response = _save_quiz_answer(client, token, document_id, question_index=5)
    assert response.status_code == 400


def test_quiz_answer_on_other_users_document_is_rejected(client):
    token, document_id = _register_and_save(client, "quizowner@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())

    other_token, _ = _register_and_save(client, "quizintruder@example.com")
    response = _save_quiz_answer(client, other_token, document_id)
    assert response.status_code == 404


def test_quiz_answers_included_in_my_materials_list(client):
    token, document_id = _register_and_save(client, "quizlist@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, _FakeJobProvider())
    _save_quiz_answer(client, token, document_id, selected_index=0)

    listing = client.get("/api/documents", headers={"Authorization": f"Bearer {token}"}).get_json()
    doc = next(d for d in listing if d["id"] == document_id)
    assert doc["quiz_answered_count"] == 1
    assert doc["quiz_correct_count"] == 1


# ---------------------------------------------------------------------------
# Explain-simpler: consent, caching, provider-not-configured
# ---------------------------------------------------------------------------


class _FakeExplainProvider:
    def __init__(self):
        self.calls = 0

    def complete_json(self, system_prompt, user_prompt):
        self.calls += 1
        return json.dumps(
            {"simple_explanation": "It makes energy.", "analogy": "Like a battery.", "main_idea": "Mitochondria power cells."}
        )


def test_explain_simpler_requires_consent(client):
    token, document_id = _register_and_save(client, "explain1@example.com")
    response = client.post(
        f"/api/documents/{document_id}/cards/card-group-1/explain-simpler",
        json={"level": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_explain_simpler_cache_hit_avoids_second_provider_call(client, monkeypatch):
    fake_provider = _FakeExplainProvider()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: fake_provider)

    token, document_id = _register_and_save(client, "explain2@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})

    first = client.post(
        f"/api/documents/{document_id}/cards/card-group-1/explain-simpler",
        json={"level": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first.status_code == 200
    assert first.get_json()["main_idea"] == "Mitochondria power cells."
    assert fake_provider.calls == 1

    second = client.post(
        f"/api/documents/{document_id}/cards/card-group-1/explain-simpler",
        json={"level": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert second.status_code == 200
    assert second.get_json() == first.get_json()
    assert fake_provider.calls == 1  # cache hit — no second call to the provider


def test_explain_simpler_without_provider_returns_friendly_error(client, monkeypatch):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: None)
    token, document_id = _register_and_save(client, "explain3@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})

    response = client.post(
        f"/api/documents/{document_id}/cards/card-group-1/explain-simpler",
        json={"level": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "ai_disabled"


def test_explain_simpler_unknown_card_returns_404(client, monkeypatch):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: _FakeExplainProvider())
    token, document_id = _register_and_save(client, "explain4@example.com")
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers={"Authorization": f"Bearer {token}"})

    response = client.post(
        f"/api/documents/{document_id}/cards/no-such-group/explain-simpler",
        json={"level": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404


def test_explain_simpler_consent_error_says_whether_never_asked_or_declined(client):
    token, document_id = _register_and_save(client, "explain5@example.com")
    url = f"/api/documents/{document_id}/cards/card-group-1/explain-simpler"
    headers = {"Authorization": f"Bearer {token}"}

    never_asked = client.post(url, json={"level": 1}, headers=headers)
    assert never_asked.status_code == 403
    assert never_asked.get_json()["ai_consent"] is None

    client.patch("/api/me/settings", json={"ai_consent": "declined"}, headers=headers)
    declined = client.post(url, json={"level": 1}, headers=headers)
    assert declined.status_code == 403
    assert declined.get_json()["ai_consent"] == "declined"


# ---------------------------------------------------------------------------
# Explain simpler for a card that isn't saved (logged-out students)
# ---------------------------------------------------------------------------

CARD_PAYLOAD = {"title": "Organelles", "text": "The mitochondria is the powerhouse of the cell.", "level": 1}


@pytest.fixture()
def fresh_rate_limit():
    flask_app_module._anonymous_explain_calls.clear()
    yield
    flask_app_module._anonymous_explain_calls.clear()


def test_logged_out_explain_needs_session_consent_and_never_calls_ai_without_it(client, monkeypatch, fresh_rate_limit):
    fake_provider = _FakeExplainProvider()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: fake_provider)

    response = client.post("/api/ai/explain-simpler", json=CARD_PAYLOAD)
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "ai_consent_required"
    assert fake_provider.calls == 0  # nothing was sent to the AI


def test_logged_out_explain_works_with_session_consent(client, monkeypatch, fresh_rate_limit):
    fake_provider = _FakeExplainProvider()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: fake_provider)

    response = client.post("/api/ai/explain-simpler", json={**CARD_PAYLOAD, "session_consent": "accepted"})
    assert response.status_code == 200
    assert response.get_json()["main_idea"] == "Mitochondria power cells."
    assert fake_provider.calls == 1


def test_logged_in_text_explain_uses_the_saved_account_choice_not_the_request(client, monkeypatch, fresh_rate_limit):
    fake_provider = _FakeExplainProvider()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: fake_provider)
    token, _ = _register_and_save(client, "explain6@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.patch("/api/me/settings", json={"ai_consent": "declined"}, headers=headers)

    # A logged-in student who chose "original text only" can't be overridden by a request flag.
    response = client.post("/api/ai/explain-simpler", json={**CARD_PAYLOAD, "session_consent": "accepted"}, headers=headers)
    assert response.status_code == 403
    assert response.get_json()["ai_consent"] == "declined"
    assert fake_provider.calls == 0


def test_logged_out_explain_is_rate_limited(client, monkeypatch, fresh_rate_limit):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: _FakeExplainProvider())
    monkeypatch.setattr(flask_app_module, "ANONYMOUS_EXPLAIN_LIMIT", 2)
    body = {**CARD_PAYLOAD, "session_consent": "accepted"}

    assert client.post("/api/ai/explain-simpler", json=body).status_code == 200
    assert client.post("/api/ai/explain-simpler", json=body).status_code == 200
    assert client.post("/api/ai/explain-simpler", json=body).status_code == 429


def test_logged_out_explain_rejects_oversized_text(client, monkeypatch, fresh_rate_limit):
    monkeypatch.setattr(jobs_module, "get_provider", lambda: _FakeExplainProvider())
    body = {**CARD_PAYLOAD, "text": "word " * 2000, "session_consent": "accepted"}
    assert client.post("/api/ai/explain-simpler", json=body).status_code == 400
