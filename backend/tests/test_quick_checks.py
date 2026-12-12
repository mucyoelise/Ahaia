"""Quick checks: answers hidden until answered, answer history, review/final
contexts, reporting a bad question, and counting toward topic understanding."""

import json
import os
import sys
import tempfile
import uuid

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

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
                "content": [{"type": "paragraph", "text": "Mitochondria make energy. Ribosomes make proteins."}],
                "source": {"page": 1},
                "word_count": 6,
                "estimated_read_seconds": 5,
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "group_id": "group-1",
            }
        ],
    }
]


def _question(text, correct_index=0):
    return {
        "question": text,
        "options": ["Make energy", "Store water", "Make proteins"],
        "correct_index": correct_index,
        "explanation": f"Because: {text}",
        "card_index": 0,
        "other_options_are_clearly_wrong": True,
    }


class _FakeProvider:
    def __init__(self, questions):
        self.questions = questions

    def complete_json(self, system_prompt, user_prompt):
        if is_answer_check(system_prompt):
            return answer_check(user_prompt, self.questions)
        return json.dumps(
            {
                "cards": [
                    {
                        "card_index": 0,
                        "title": "Organelles",
                        "explanation": "Mitochondria make energy and ribosomes make proteins.",
                        "key_terms": [],
                        "example": None,
                    }
                ],
                "quick_check": self.questions,
            }
        )


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _setup(client, topic_id=None):
    """Registers a learner, saves an AI-enhanced document with two questions.
    Returns (auth headers, document id)."""
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    )
    auth = {"Authorization": f"Bearer {response.get_json()['token']}"}
    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers=auth)
    payload = {
        "title": "Cells",
        "source_type": "pdf",
        "layout": "document",
        "content_hash": uuid.uuid4().hex,
        "topics": SAMPLE_TOPICS,
        "warnings": [],
    }
    if topic_id is not None:
        payload["topic_id"] = topic_id
    document_id = client.post("/api/documents", json=payload, headers=auth).get_json()["document"]["id"]
    provider = _FakeProvider([_question("What do mitochondria do?"), _question("What do ribosomes do?", 2)])
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, provider)
    return auth, document_id


def _new_topic(client, auth):
    return client.post("/me/topics", json={"name": f"Biology {uuid.uuid4().hex[:6]}"}, headers=auth).get_json()["topic"]


def _answer(client, auth, document_id, question_index, selected_index, context=None):
    body = {"topic_id": "topic-1", "question_index": question_index, "selected_index": selected_index}
    if context:
        body["context"] = context
    return client.patch(f"/api/documents/{document_id}/quiz-answers", json=body, headers=auth)


def _detail(client, auth, document_id):
    return client.get(f"/api/documents/{document_id}", headers=auth).get_json()


def _topic_card(client, auth, topic_id):
    return next(t for t in client.get("/me/topics", headers=auth).get_json()["topics"] if t["topic_id"] == topic_id)


def test_correct_answer_is_not_sent_before_answering(client):
    auth, document_id = _setup(client)
    questions = _detail(client, auth, document_id)["topics"][0]["quick_check"]
    assert [q["index"] for q in questions] == [0, 1]
    for q in questions:
        assert "correct_index" not in q and "explanation" not in q

    result = _answer(client, auth, document_id, 1, 0).get_json()
    assert result["correct"] is False and result["correct_index"] == 2
    assert result["explanation"] == "Because: What do ribosomes do?"


def test_out_of_range_option_and_bad_context_are_rejected(client):
    auth, document_id = _setup(client)
    assert _answer(client, auth, document_id, 0, 7).status_code == 400
    assert _answer(client, auth, document_id, 0, 0, context="homework").status_code == 400
    for context in ("topic", "review", "final"):
        assert _answer(client, auth, document_id, 0, 0, context=context).status_code == 200


def test_quick_checks_count_toward_topic_understanding_when_filed(client):
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    )
    auth_for_topic = {"Authorization": f"Bearer {response.get_json()['token']}"}
    topic = _new_topic(client, auth_for_topic)

    auth, document_id = _setup(client, topic_id=topic["id"])
    assert _topic_card(client, auth, topic["id"])["status"] == "not_started"

    _answer(client, auth, document_id, 0, 1)  # wrong
    _answer(client, auth, document_id, 0, 0)  # retry: right
    _answer(client, auth, document_id, 1, 2, context="final")  # right

    card = _topic_card(client, auth, topic["id"])
    assert card["attempt_count"] == 3
    assert card["quick_check_count"] == 3 and card["quiz_attempt_count"] == 0
    assert card["correct_count"] == 2
    # newest-first weights 1, 0.8, 0.64 -> (1 + 0.8) / 2.44
    assert card["mastery"] == pytest.approx(1.8 / 2.44)
    assert card["status"] == "improving"

    knowledge = client.get("/knowledge-map", headers=auth).get_json()["topics"]
    assert next(t for t in knowledge if t["topic_id"] == topic["id"])["attempt_count"] == 3


def test_unfiled_material_does_not_count_until_filed(client):
    auth, document_id = _setup(client)
    _answer(client, auth, document_id, 0, 0)
    topic = _new_topic(client, auth)
    assert _topic_card(client, auth, topic["id"])["attempt_count"] == 0

    client.patch(f"/api/documents/{document_id}", json={"topic_id": topic["id"]}, headers=auth)
    assert _topic_card(client, auth, topic["id"])["attempt_count"] == 1


def test_reset_progress_clears_answer_history(client):
    auth, document_id = _setup(client)
    topic = _new_topic(client, auth)
    client.patch(f"/api/documents/{document_id}", json={"topic_id": topic["id"]}, headers=auth)
    _answer(client, auth, document_id, 0, 0)

    client.post(f"/api/documents/{document_id}/reset", headers=auth)
    assert _topic_card(client, auth, topic["id"])["attempt_count"] == 0
    assert _detail(client, auth, document_id)["quiz_results"] == {}


def test_reporting_a_question_hides_it_and_drops_its_answers(client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "regenerate_quick_check", lambda *args, **kwargs: True)
    auth, document_id = _setup(client)
    topic = _new_topic(client, auth)
    client.patch(f"/api/documents/{document_id}", json={"topic_id": topic["id"]}, headers=auth)
    _answer(client, auth, document_id, 0, 1)
    _answer(client, auth, document_id, 1, 2)

    response = client.post(
        f"/api/documents/{document_id}/quick-checks/flag",
        json={"topic_id": "topic-1", "question_index": 0, "reason": "Two answers look right"},
        headers=auth,
    )
    assert response.status_code == 200 and response.get_json()["replacement_requested"] is True

    detail = _detail(client, auth, document_id)
    assert [q["index"] for q in detail["topics"][0]["quick_check"]] == [1]  # index of the rest unchanged
    assert list(detail["quiz_results"]["topic-1"].keys()) == ["1"]
    assert _topic_card(client, auth, topic["id"])["attempt_count"] == 1

    assert _answer(client, auth, document_id, 0, 0).status_code == 400  # hidden question can't be answered
    again = client.post(
        f"/api/documents/{document_id}/quick-checks/flag",
        json={"topic_id": "topic-1", "question_index": 0},
        headers=auth,
    )
    assert again.status_code == 400


def test_replacement_questions_are_appended_without_duplicates(client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "regenerate_quick_check", lambda *args, **kwargs: False)
    auth, document_id = _setup(client)
    client.post(
        f"/api/documents/{document_id}/quick-checks/flag",
        json={"topic_id": "topic-1", "question_index": 0},
        headers=auth,
    )

    provider = _FakeProvider(
        [
            _question("What do mitochondria do?"),  # the reported one: never comes back
            _question("Which organelle makes energy?"),
            _question("Which organelle makes proteins?", 2),
        ]
    )
    jobs_module._run_regeneration(flask_app_module.DB_PATH, document_id, "topic-1", provider)

    questions = _detail(client, auth, document_id)["topics"][0]["quick_check"]
    assert [(q["index"], q["question"]) for q in questions] == [
        (1, "What do ribosomes do?"),
        (2, "Which organelle makes energy?"),
        (3, "Which organelle makes proteins?"),
    ]


def test_cannot_report_on_someone_elses_document(client):
    _, document_id = _setup(client)
    other, _ = _setup(client)
    response = client.post(
        f"/api/documents/{document_id}/quick-checks/flag",
        json={"topic_id": "topic-1", "question_index": 0},
        headers=other,
    )
    assert response.status_code == 404
