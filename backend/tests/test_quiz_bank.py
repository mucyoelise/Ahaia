"""The Quizzes page: demo content is gone, learners only get questions from topics they
are actively pursuing, and documents fill the bank with checked AI questions."""

import json
import os
import sqlite3
import sys
import tempfile
import uuid

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import app as flask_app_module  # noqa: E402
import rechunk  # noqa: E402
import seed  # noqa: E402
from llm import jobs as jobs_module  # noqa: E402
from llm.errors import ProviderRequestError  # noqa: E402
from llm.questions import question_target, share_out, verify_questions  # noqa: E402
from scripts.remove_demo_quiz import DEMO_QUESTIONS, remove_demo_content  # noqa: E402
from tests.ai_fakes import FakeAI  # noqa: E402

flask_app_module.app.config["TESTING"] = True


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Background jobs started by the routes must never reach a provider in a test."""
    monkeypatch.setattr(jobs_module, "get_provider", lambda: None)


def _db():
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _register(client, consent="accepted"):
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    )
    auth = {"Authorization": f"Bearer {response.get_json()['token']}"}
    if consent:
        client.patch("/api/me/settings", json={"ai_consent": consent}, headers=auth)
    return auth


def _pursue(client, auth, name=None):
    name = name or f"Topic {uuid.uuid4().hex[:8]}"
    return client.post("/me/topics", json={"name": name}, headers=auth).get_json()["topic"]


def _add_question(client, auth, topic_id, text=None):
    text = text or f"Hand-made {uuid.uuid4().hex[:8]}?"
    options = [{"text": "yes", "is_correct": True, "explanation": "It is."}, {"text": "no", "is_correct": False}]
    response = client.post("/questions", json={"text": text, "topic_id": topic_id, "options": options}, headers=auth)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["id"]


def _sections(*card_counts):
    """Document topics with the given number of one-part cards each."""
    sections, number = [], 0
    for index, card_count in enumerate(card_counts, start=1):
        cards = []
        for _ in range(card_count):
            number += 1
            cards.append({
                "id": f"c-{number}-p1", "group_id": f"c-{number}", "topic_id": f"t-{index}", "title": f"Card {number}",
                "order": len(cards) + 1, "part_number": 1, "total_parts": 1, "title_source": "slide_title",
                "content": [{"type": "paragraph", "text": f"Alpha{number} beta{number} gamma{number} delta{number} facts."}],
                "source": {"slide": number}, "word_count": 5, "estimated_read_seconds": 5,
            })
        sections.append({"id": f"t-{index}", "title": f"Section {index}", "order": index, "cards": cards})
    return sections


def _upload(client, auth, sections, **extra):
    payload = {"title": "Deck", "source_type": "pptx", "layout": "slides", "content_hash": uuid.uuid4().hex,
               "topics": sections, **extra}
    return client.post("/api/documents", json=payload, headers=auth).get_json()["document"]["id"]


def _run(document_id, provider):
    jobs_module._run_job(document_id, flask_app_module.DB_PATH, provider)
    return provider


def _quiz(client, auth, topic_id=None, count=50):
    url = f"/quiz/random?count={count}" + (f"&topic_id={topic_id}" if topic_id is not None else "")
    response = client.get(url, headers=auth)
    assert response.status_code == 200
    return response.get_json()


def _quiz_topics(client, auth):
    return client.get("/quiz/topics", headers=auth).get_json()


def _quick_checks(client, auth, document_id):
    detail = client.get(f"/api/documents/{document_id}", headers=auth).get_json()
    return {t["id"]: t["quick_check"] or [] for t in detail["topics"]}


def _bank_rows(document_id):
    conn = _db()
    rows = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE document_id = ? ORDER BY id", (document_id,))]
    conn.close()
    return rows


def _mastery(client, auth, topic_id):
    topics = client.get("/knowledge-map", headers=auth).get_json()["topics"]
    return next(t for t in topics if t["topic_id"] == topic_id)


# ---------------------------------------------------------------------------
# Demo content
# ---------------------------------------------------------------------------


def test_seeding_adds_accounts_but_no_quiz_content(client):
    topics = json.loads(seed.SEED_FILE.read_text(encoding="utf-8"))["topics"]
    assert topics == []
    conn = _db()
    assert seed.seed_quiz_content(conn, topics) == (0, 0)
    seed.seed_demo_accounts(conn, "pw")
    names = {row[0] for row in conn.execute("SELECT name FROM topics")}
    conn.close()
    assert not names & set(DEMO_QUESTIONS)


def _add_demo_content(conn):
    """An old database, as the former seed.py left it."""
    question_ids = []
    for name, texts in DEMO_QUESTIONS.items():
        topic_id = conn.execute("INSERT INTO topics (name) VALUES (?)", (name,)).lastrowid
        for text in texts:
            question_id = conn.execute("INSERT INTO questions (text, topic_id) VALUES (?, ?)", (text, topic_id)).lastrowid
            conn.execute("INSERT INTO options (question_id, text, is_correct) VALUES (?, 'a', 1)", (question_id,))
            question_ids.append(question_id)
    conn.commit()
    return question_ids


def test_cleanup_removes_demo_topics_and_keeps_past_answers(client):
    auth = _register(client)
    conn = _db()
    question_ids = _add_demo_content(conn)
    demo_ids = [row[0] for row in conn.execute("SELECT topic_id FROM questions WHERE id IN (%s)" % ",".join(map(str, question_ids)))]
    client.post("/me/topics", json={"topic_id": demo_ids[0]}, headers=auth)
    option_id = conn.execute("SELECT id FROM options WHERE question_id = ?", (question_ids[0],)).fetchone()[0]
    answer = {"question_id": question_ids[0], "selected_option_id": option_id, "time_spent_ms": 1200}
    assert client.post("/attempts", json=answer, headers=auth).status_code == 201

    removed = remove_demo_content(conn)
    assert removed == {"topics": 4, "questions": 8, "attempts_kept": 1, "topics_kept": []}
    assert remove_demo_content(conn)["topics"] == 0  # running again finds nothing

    assert not {t["name"] for t in client.get("/topics").get_json()} & set(DEMO_QUESTIONS)
    marks = ",".join("?" * len(question_ids))
    for table, column in (("questions", "id"), ("options", "question_id")):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} IN ({marks})", question_ids).fetchone()[0] == 0
    assert client.get("/me/topics", headers=auth).get_json()["topics"] == []

    # The answer still counts in the totals, labelled; nothing that reads it fails.
    [attempt] = client.get("/attempts/me", headers=auth).get_json()
    assert attempt["topic_name"] == "Removed topic" and attempt["topic_removed"] is True
    assert attempt["question_text"] == DEMO_QUESTIONS["Neural Networks & Latent Space"][0]
    assert attempt["is_correct"] == 1 and attempt["time_spent_ms"] == 1200
    assert client.get("/stats", headers=auth).get_json() == []
    assert all(t["attempt_count"] == 0 for t in client.get("/knowledge-map", headers=auth).get_json()["topics"])

    # SQLite hands the freed ids out again: the old answer must not follow them.
    topic = _pursue(client, auth)
    for _ in question_ids:
        _add_question(client, auth, topic["id"])
    assert _mastery(client, auth, topic["id"])["attempt_count"] == 0
    conn.close()


def test_cleanup_keeps_a_demo_topic_a_learner_really_uses(client):
    auth = _register(client)
    conn = _db()
    _add_demo_content(conn)
    name = "Quantum Tensor Systems"
    topic_id = conn.execute("SELECT id FROM topics WHERE name = ?", (name,)).fetchone()[0]
    _upload(client, auth, _sections(1), topic_id=topic_id)
    removed = remove_demo_content(conn)
    assert removed["topics"] == 3 and removed["questions"] == 8 and removed["topics_kept"] == [name]
    conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))  # leave the shared test database clean
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Only the learner's active topics
# ---------------------------------------------------------------------------


def test_quiz_topics_are_the_active_ones_in_the_learners_order(client):
    auth = _register(client)
    a, b, c, paused = (_pursue(client, auth) for _ in range(4))
    client.post("/topics", json={"name": f"Not mine {uuid.uuid4().hex}"}, headers=auth)
    client.put("/me/topics/order", json={"topic_ids": [c["id"], a["id"], b["id"], paused["id"]]}, headers=auth)
    client.patch(f"/me/topics/{b['id']}", json={"pinned": True}, headers=auth)
    client.patch(f"/me/topics/{paused['id']}", json={"state": "paused"}, headers=auth)
    _add_question(client, auth, a["id"])

    topics = _quiz_topics(client, auth)["topics"]
    assert [t["topic_id"] for t in topics] == [b["id"], c["id"], a["id"]]
    assert [t["question_count"] for t in topics] == [0, 0, 1]
    assert _quiz_topics(client, _register(client))["topics"] == []


def test_quiz_endpoints_only_return_questions_from_active_topics(client):
    auth, other = _register(client), _register(client)
    active, paused, done = (_pursue(client, auth) for _ in range(3))
    not_mine = _pursue(client, other)
    texts = {t["id"]: f"{uuid.uuid4().hex}?" for t in (active, paused, done, not_mine)}
    for topic_id, text in texts.items():
        _add_question(client, other, topic_id, text)
    client.patch(f"/me/topics/{paused['id']}", json={"state": "paused"}, headers=auth)
    client.patch(f"/me/topics/{done['id']}", json={"state": "completed"}, headers=auth)

    assert [q["text"] for q in _quiz(client, auth)] == [texts[active["id"]]]
    assert [q["text"] for q in client.get("/questions", headers=auth).get_json()] == [texts[active["id"]]]
    for topic in (paused, done, not_mine):
        assert _quiz(client, auth, topic["id"]) == []
        assert client.get(f"/questions?topic_id={topic['id']}", headers=auth).get_json() == []
        assert client.get(f"/search?q={texts[topic['id']][:20]}", headers=auth).get_json()["count"] == 0
    assert client.get(f"/search?q={texts[active['id']][:20]}", headers=auth).get_json()["count"] == 1
    assert _quiz(client, auth, "nonsense") == []

    for url in ("/quiz/topics", "/quiz/random", "/questions", "/search?q=a", "/stats"):
        assert client.get(url).status_code == 401


def test_a_quiz_does_not_give_its_answers_away(client):
    auth = _register(client)
    topic = _pursue(client, auth)
    question_id = _add_question(client, auth, topic["id"])
    [question] = _quiz(client, auth, topic["id"])
    assert [set(option) for option in question["options"]] == [{"id", "text"}] * 2
    right = next(o for o in question["options"] if o["text"] == "yes")
    body = {"question_id": question_id, "selected_option_id": right["id"], "time_spent_ms": 5}
    assert client.post("/attempts", json=body, headers=auth).get_json() == {"is_correct": True, "explanation": "It is."}


def test_hand_made_question_needs_a_topic(client):
    auth = _register(client)
    body = {"text": "Lost?", "options": [{"text": "a", "is_correct": True}]}
    assert client.post("/questions", json=body, headers=auth).status_code == 400
    assert client.post("/questions", json={**body, "topic_id": 999999}, headers=auth).status_code == 400


# ---------------------------------------------------------------------------
# How many questions, and where
# ---------------------------------------------------------------------------


def test_question_target():
    assert [question_target(n, 1) for n in (0, 1, 6, 16, 17, 40, 60, 500)] == [0, 4, 4, 4, 5, 10, 15, 15]
    assert question_target(12, 6) == 6  # every section keeps a quick check
    assert question_target(40, 30) == 15


def test_share_out_covers_every_section_then_follows_size():
    assert share_out(5, {"a": 17}, {}) == {"a": 5}
    assert share_out(6, {"a": 12, "b": 4, "c": 4}, {}) == {"a": 4, "b": 1, "c": 1}
    assert share_out(2, {"a": 1, "b": 9, "c": 8}, {}) == {"a": 0, "b": 1, "c": 1}
    assert share_out(3, {"a": 4, "b": 4}, {"a": 3}) == {"a": 0, "b": 3}
    assert share_out(3, {"a": 0}, {}) == {"a": 0}


@pytest.mark.parametrize("cards, expected", [((17,), 5), ((6,), 4), ((10, 4, 3), 5)])
def test_filed_document_gets_enough_questions_in_player_and_quizzes(client, cards, expected):
    auth = _register(client)
    topic = _pursue(client, auth)
    document_id = _upload(client, auth, _sections(*cards), topic_id=topic["id"])
    ai = _run(document_id, FakeAI())

    checks = _quick_checks(client, auth, document_id)
    assert sum(map(len, checks.values())) == expected
    assert all(checks.values())  # no section without a quick check
    quiz = _quiz(client, auth, topic["id"])
    assert {q["text"] for q in quiz} == {q["question"] for section in checks.values() for q in section}
    assert len(quiz) == expected
    cards_in_player = {q["question"]: q["group_id"] for section in checks.values() for q in section}
    assert all(q["document_id"] == document_id and q["group_id"] == cards_in_player[q["text"]] for q in quiz)
    [listed] = _quiz_topics(client, auth)["topics"]
    assert listed["question_count"] == expected and listed["document_count"] == 1

    calls = ai.calls
    _run(document_id, ai)  # opening the document again asks for nothing more
    assert ai.calls == calls


def test_filtered_out_questions_are_asked_for_again(client):
    auth = _register(client)
    topic = _pursue(client, auth)
    document_id = _upload(client, auth, _sections(17), topic_id=topic["id"])
    bad = [
        {"question": "Why is this important?"}, {"other_options_are_clearly_wrong": False}, {"correct_index": 9},
        {"question": "What does the study in Card 3 evaluate?"}, {"explanation": "Card 3 says so."},
    ]
    ai = _run(document_id, FakeAI(spoil=lambda number: bad[number] if number < 5 else {}))
    assert ai.asked == [5, 5]
    assert len(_quiz(client, auth, topic["id"])) == 5


def test_question_the_check_disagrees_with_is_dropped_and_replaced(client):
    auth = _register(client)
    topic = _pursue(client, auth)
    document_id = _upload(client, auth, _sections(6), topic_id=topic["id"])
    ai = _run(document_id, FakeAI(disagree={1}))
    assert ai.asked == [4, 1]
    assert {q["text"] for q in _quiz(client, auth, topic["id"])} == {f"Question {n}?" for n in (0, 2, 3, 4)}


def test_answer_check_never_sees_the_marked_answer():
    class Recorder(FakeAI):
        pass

    ai = Recorder()
    ai.questions = [{"number": n, "question": f"Q{n}?", "options": ["right", "x", "y", "z"], "correct_index": 0,
                     "explanation": "SECRET", "group_id": "g"} for n in range(12)]
    kept = verify_questions(ai, ai.questions, {"g": "source"})
    assert kept == ai.questions
    [prompt] = ai.checked
    assert "SECRET" not in prompt and "correct" not in prompt.split("Questions:")[1]
    sent = json.loads(prompt[prompt.index("[{\"question_index\": 0"):])
    assert len({item["options"].index("right") for item in sent}) > 1  # its position gives nothing away
    # a question that isn't tied to a card can't be checked
    assert verify_questions(ai, [{**ai.questions[0], "group_id": None}], {"g": "source"}) == []


def test_unusable_check_reply_keeps_nothing():
    class Broken:
        def complete_json(self, *_):
            return self.reply

    question = {"question": "Q?", "options": ["a", "b"], "correct_index": 0, "explanation": "e", "group_id": "g"}
    for reply in ("not json", "[]", '{"answers": null}', '{"answers": [{"question_index": 0, "answer_index": null}]}',
                  '{"answers": [{"question_index": [0], "answer_index": 0}]}'):
        ai = Broken()
        ai.reply = reply
        assert verify_questions(ai, [question], {"g": "source"}) == []


def test_short_material_stops_after_two_extra_attempts_and_says_so(client):
    auth = _register(client)
    document_id = _upload(client, auth, _sections(1), topic_id=_pursue(client, auth)["id"])
    ai = _run(document_id, FakeAI(spoil=lambda number: {"correct_index": 9} if number else {}))
    assert ai.asked == [4, 3, 3]
    [listed] = client.get("/api/documents", headers=auth).get_json()
    assert listed["question_count"] == 1 and listed["questions_limited"] is True
    _run(document_id, ai)
    assert ai.asked == [4, 3, 3]  # not tried again on every visit


def test_unreachable_ai_is_tried_again_next_time(client):
    class Down(FakeAI):
        down = True

        def complete_json(self, system_prompt, user_prompt):
            if self.down and "These questions already exist" in user_prompt:
                raise ProviderRequestError("down")
            return super().complete_json(system_prompt, user_prompt)

    auth = _register(client)
    document_id = _upload(client, auth, _sections(6), topic_id=_pursue(client, auth)["id"])
    ai = _run(document_id, Down(disagree={0, 1}))
    [listed] = client.get("/api/documents", headers=auth).get_json()
    assert listed["question_count"] == 2 and listed["questions_limited"] is False
    ai.down = False
    _run(document_id, ai)
    assert sum(map(len, _quick_checks(client, auth, document_id).values())) == 4


def test_no_question_about_a_card_whose_explanation_was_rejected(client):
    class OffTopic(FakeAI):
        def complete_json(self, system_prompt, user_prompt):
            data = json.loads(super().complete_json(system_prompt, user_prompt))
            for card in data.get("cards", []):
                if card["title"] == "Card 1":
                    card["explanation"] = "Entirely unrelated rambling concerning medieval castles somewhere."
            return json.dumps(data)

    auth = _register(client)
    document_id = _upload(client, auth, _sections(3), topic_id=_pursue(client, auth)["id"])
    _run(document_id, OffTopic())
    [questions] = _quick_checks(client, auth, document_id).values()
    assert len(questions) == 4
    assert "c-1" not in {q["group_id"] for q in questions}


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


def test_no_consent_means_no_questions_and_no_ai_calls(client, monkeypatch):
    ai = FakeAI()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: ai)
    for consent in (None, "declined"):
        auth = _register(client, consent)
        topic = _pursue(client, auth)
        document_id = _upload(client, auth, _sections(6), topic_id=topic["id"])
        client.patch(f"/api/documents/{document_id}", json={"topic_id": topic["id"]}, headers=auth)
        assert client.post(f"/api/documents/{document_id}/enhance", headers=auth).status_code == 403
        assert _quiz_topics(client, auth)["ai_consent"] == consent
        assert _quiz_topics(client, auth)["topics"][0]["question_count"] == 0
        assert _quiz(client, auth) == []
    # Switched off while a job was waiting its turn: it stops before sending anything.
    _run(document_id, ai)
    assert ai.calls == 0


class _Immediately:
    """threading.Thread, but start() runs the target right away."""

    def __init__(self, target, args=(), daemon=None):
        self.run = lambda: target(*args)

    def start(self):
        self.run()


def test_filing_or_turning_ai_on_prepares_the_questions(client, monkeypatch):
    ai = FakeAI()
    monkeypatch.setattr(jobs_module, "get_provider", lambda: ai)
    monkeypatch.setattr(jobs_module.threading, "Thread", _Immediately)
    auth = _register(client, None)
    topic = _pursue(client, auth)
    filed = _upload(client, auth, _sections(6), topic_id=topic["id"])
    unfiled = _upload(client, auth, _sections(6))
    assert ai.calls == 0

    client.patch("/api/me/settings", json={"ai_consent": "accepted"}, headers=auth)
    assert len(_bank_rows(filed)) == 4 and _bank_rows(unfiled) == []

    client.patch(f"/api/documents/{unfiled}", json={"topic_id": topic["id"]}, headers=auth)
    assert len(_bank_rows(unfiled)) == 4


# ---------------------------------------------------------------------------
# Document questions through their life
# ---------------------------------------------------------------------------


def _deck(client, sections=None):
    auth = _register(client)
    topic = _pursue(client, auth)
    document_id = _upload(client, auth, sections or _sections(6), topic_id=topic["id"])
    _run(document_id, FakeAI())
    return auth, topic, document_id


def _answer_quiz(client, auth, question):
    body = {"question_id": question["id"], "selected_option_id": question["options"][0]["id"], "time_spent_ms": 10}
    return client.post("/attempts", json=body, headers=auth)


def test_questions_from_an_upload_stay_with_its_owner(client):
    auth, topic, _ = _deck(client)
    [question] = _quiz(client, auth, topic["id"], count=1)
    other = _register(client)
    client.post("/me/topics", json={"topic_id": topic["id"]}, headers=other)
    assert _quiz(client, other) == [] and client.get("/questions", headers=other).get_json() == []
    assert _quiz_topics(client, other)["topics"][0]["question_count"] == 0
    assert _answer_quiz(client, other, question).status_code == 404
    assert _answer_quiz(client, auth, question).status_code == 201
    assert client.get("/stats", headers=other).get_json() == []


def test_both_kinds_of_answer_feed_the_knowledge_map(client):
    auth, topic, document_id = _deck(client)
    _answer_quiz(client, auth, _quiz(client, auth, topic["id"])[0])
    client.patch(f"/api/documents/{document_id}/quiz-answers",
                 json={"topic_id": "t-1", "question_index": 1, "selected_index": 0}, headers=auth)
    mastery = _mastery(client, auth, topic["id"])
    assert (mastery["quiz_attempt_count"], mastery["quick_check_count"]) == (1, 1)
    [recent] = client.get("/attempts/me", headers=auth).get_json()
    assert recent["topic_name"] == topic["name"] and recent["topic_removed"] is False


def test_moving_or_unfiling_a_document_moves_its_questions(client):
    auth, topic, document_id = _deck(client)
    ids = [row["id"] for row in _bank_rows(document_id)]
    _answer_quiz(client, auth, _quiz(client, auth, topic["id"])[0])

    other = _pursue(client, auth)
    client.patch(f"/api/documents/{document_id}", json={"topic_id": other["id"]}, headers=auth)
    assert _quiz(client, auth, topic["id"]) == [] and len(_quiz(client, auth, other["id"])) == 4
    assert _mastery(client, auth, other["id"])["attempt_count"] == 1

    client.patch(f"/api/documents/{document_id}", json={"topic_id": None}, headers=auth)
    assert _quiz(client, auth) == []
    assert all(t["attempt_count"] == 0 for t in client.get("/knowledge-map", headers=auth).get_json()["topics"])
    client.patch(f"/api/documents/{document_id}", json={"topic_id": topic["id"]}, headers=auth)
    assert [row["id"] for row in _bank_rows(document_id)] == ids


def test_deleting_a_document_removes_its_questions(client):
    auth, topic, document_id = _deck(client)
    _answer_quiz(client, auth, _quiz(client, auth, topic["id"])[0])
    assert client.delete(f"/api/documents/{document_id}", headers=auth).status_code == 200
    assert _quiz(client, auth) == [] and _bank_rows(document_id) == []
    assert client.get("/attempts/me", headers=auth).get_json() == []


def test_reupload_and_start_fresh_make_no_duplicates(client):
    auth, topic, document_id = _deck(client)
    before = _bank_rows(document_id)
    conn = _db()
    content_hash = conn.execute("SELECT content_hash FROM documents WHERE id = ?", (document_id,)).fetchone()[0]
    conn.close()
    assert _upload(client, auth, _sections(6), topic_id=topic["id"], content_hash=content_hash) == document_id
    _run(document_id, FakeAI())
    assert _bank_rows(document_id) == before

    _answer_quiz(client, auth, _quiz(client, auth, topic["id"])[0])
    client.post(f"/api/documents/{document_id}/reset", json={"topics": _sections(6)}, headers=auth)
    assert _bank_rows(document_id) == [] and client.get("/attempts/me", headers=auth).get_json() == []
    _run(document_id, FakeAI())
    assert len(_bank_rows(document_id)) == 4 == len({row["text"] for row in _bank_rows(document_id)})


def test_rechunk_keeps_matching_questions_and_the_answers_to_dropped_ones(client):
    from tests.test_stable_ids import DECK, _chunk

    auth, topic, document_id = _deck(client, _chunk(DECK))
    for question in _quiz(client, auth, topic["id"]):
        _answer_quiz(client, auth, question)
    conn = _db()
    rechunk.replace_cards(conn, document_id, _chunk(DECK[1:]))  # the first slide is gone
    conn.close()
    assert len(_bank_rows(document_id)) == 3
    assert len(_quiz(client, auth, topic["id"])) == 3
    assert _mastery(client, auth, topic["id"])["attempt_count"] == 4


def test_reported_question_leaves_both_places_and_is_replaced(client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "regenerate_quick_check", lambda *args: True)
    auth, topic, document_id = _deck(client)
    reported = _bank_rows(document_id)[0]
    question = next(q for q in _quiz(client, auth, topic["id"]) if q["id"] == reported["id"])
    _answer_quiz(client, auth, question)
    client.post(f"/api/documents/{document_id}/quick-checks/flag",
                json={"topic_id": "t-1", "question_index": reported["question_index"]}, headers=auth)
    assert reported["text"] not in {q["text"] for q in _quiz(client, auth, topic["id"])}
    assert client.get("/attempts/me", headers=auth).get_json() == []

    ai = FakeAI()
    ai.questions = [{"number": n, "question": f"Question {n}?", "options": ["a", "b"], "correct_index": 0} for n in range(4)]
    jobs_module._run_regeneration(flask_app_module.DB_PATH, document_id, "t-1", ai)
    assert ai.asked == [1] and len(ai.checked) == 1
    texts = {q["text"] for q in _quiz(client, auth, topic["id"])}
    assert len(texts) == 4 and "Question 4?" in texts and reported["text"] not in texts
