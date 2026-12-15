import json
import os
import sqlite3
import sys
import tempfile
import uuid
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import app as flask_app_module  # noqa: E402
import learning_report  # noqa: E402

flask_app_module.app.config["TESTING"] = True

# Every test uses this fixed "now", so the 7-day window is 2026-12-09 .. 2026-12-15
# and the previous week 2026-12-02 .. 2026-12-08 (UTC unless a test says otherwise).
NOW = datetime(2026, 12, 15, 12, 0, 0)

CARDS = [
    {"title": "Organelles", "group_id": "g-organelles"},
    {"title": "Membranes", "group_id": "g-membranes"},
    {"title": "Mitosis", "group_id": "g-mitosis"},
]


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _register(client):
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    )
    assert response.status_code == 201, response.get_json()
    body = response.get_json()
    return body["user"]["id"], {"Authorization": f"Bearer {body['token']}"}


def _db():
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _report(user_id, tz_offset=0, now=NOW):
    conn = _db()
    try:
        return learning_report.build_report(conn, user_id, flask_app_module.compute_mastery, tz_offset, now=now)
    finally:
        conn.close()


def _pursued_topic(client, auth, goal=None):
    response = client.post("/topics", json={"name": f"Topic {uuid.uuid4().hex[:8]}"}, headers=auth)
    assert response.status_code == 201, response.get_json()
    topic_id = response.get_json()["id"]
    assert client.post("/me/topics", json={"topic_id": topic_id}, headers=auth).status_code in (200, 201)
    if goal is not None:
        response = client.patch(f"/me/topics/{topic_id}", json={"goal_mastery": goal}, headers=auth)
        assert response.status_code == 200, response.get_json()
    return topic_id


def _question(client, auth, topic_id, text="What is a cell?"):
    response = client.post(
        "/questions",
        json={
            "text": text,
            "topic_id": topic_id,
            "options": [{"text": "Right", "is_correct": True}, {"text": "Wrong", "is_correct": False}],
        },
        headers=auth,
    )
    assert response.status_code == 201, response.get_json()
    question_id = response.get_json()["id"]
    conn = _db()
    options = {
        bool(row["is_correct"]): row["id"]
        for row in conn.execute("SELECT id, is_correct FROM options WHERE question_id = ?", (question_id,))
    }
    conn.close()
    return question_id, options


def _answer(user_id, question, correct, at):
    """A Quizzes-page answer given at a chosen UTC time."""
    question_id, options = question
    conn = _db()
    conn.execute(
        "INSERT INTO attempts (user_id, question_id, selected_option_id, is_correct, time_spent_ms, created_at)"
        " VALUES (?, ?, ?, ?, 1000, ?)",
        (user_id, question_id, options[correct], int(correct), at),
    )
    conn.commit()
    conn.close()


def _document(client, auth, topic_id=None, title="Cell Biology"):
    topics = [
        {
            "id": "topic-1",
            "title": "Cells",
            "order": 1,
            "cards": [
                {
                    "id": f"card-{i}",
                    "topic_id": "topic-1",
                    "title": card["title"],
                    "order": i,
                    "content": [{"type": "paragraph", "text": f"About {card['title']}."}],
                    "source": {"page": i},
                    "word_count": 2,
                    "estimated_read_seconds": 5,
                    "title_source": "heading",
                    "part_number": 1,
                    "total_parts": 1,
                    "group_id": card["group_id"],
                }
                for i, card in enumerate(CARDS, start=1)
            ],
        }
    ]
    payload = {
        "title": title, "source_type": "pdf", "layout": "document",
        "content_hash": uuid.uuid4().hex, "topics": topics, "warnings": [],
    }
    if topic_id is not None:
        payload["topic_id"] = topic_id
    response = client.post("/api/documents", json=payload, headers=auth)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["document"]["id"]


def _set_quick_checks(document_id, questions):
    conn = _db()
    conn.execute(
        "UPDATE document_cards SET quick_checks_json = ? WHERE document_id = ?",
        (json.dumps({"topic-1": questions}), document_id),
    )
    conn.commit()
    conn.close()


def _quick_check_answer(user_id, document_id, index, correct, at, context="topic"):
    conn = _db()
    conn.execute(
        "INSERT INTO quick_check_attempts (user_id, document_id, topic_id, question_index, selected_index,"
        " is_correct, context, created_at) VALUES (?, ?, 'topic-1', ?, 0, ?, ?, ?)",
        (user_id, document_id, index, int(correct), context, at),
    )
    conn.commit()
    conn.close()


def _set_timestamps(table, user_id, at):
    conn = _db()
    column = "updated_at"
    conn.execute(f"UPDATE {table} SET {column} = ? WHERE user_id = ?", (at, user_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


def test_report_requires_login(client):
    assert client.get("/me/report").status_code == 401


def test_route_returns_every_section(client):
    _, auth = _register(client)
    response = client.get("/me/report?tz_offset=-120", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == {"period", "activity", "accuracy", "topics", "review", "materials"}
    assert body["period"]["tz_offset"] == -120
    assert body["period"]["days"] == 7


@pytest.mark.parametrize("raw,expected", [(None, 0), ("abc", 0), ("-120", -120), ("330", 330), ("9999", 0)])
def test_parse_tz_offset(raw, expected):
    assert learning_report.parse_tz_offset(raw) == expected


# ---------------------------------------------------------------------------
# Empty account
# ---------------------------------------------------------------------------


def test_new_learner_gets_an_empty_but_complete_report(client):
    user_id, _ = _register(client)
    report = _report(user_id)

    assert report["period"]["start_date"] == "2026-12-09"
    assert report["period"]["end_date"] == "2026-12-15"
    assert [day["date"] for day in report["activity"]["days"]] == [f"2026-12-{d:02d}" for d in range(9, 16)]
    assert not any(day["active"] for day in report["activity"]["days"])
    assert report["activity"]["active_days"] == 0
    assert report["activity"]["current_streak"] == 0
    assert report["activity"]["longest_streak"] == 0
    assert report["accuracy"]["this_week"]["quiz"] == {"answered": 0, "correct": 0}
    assert report["topics"] == []
    assert report["review"]["confused_cards"] == []
    assert report["review"]["repeated_misses"] == []
    assert report["materials"] == []


# ---------------------------------------------------------------------------
# Activity and streaks
# ---------------------------------------------------------------------------


def test_activity_counts_real_days_and_streaks(client):
    user_id, auth = _register(client)
    question = _question(client, auth, _pursued_topic(client, auth))
    # A 3-day run earlier (Dec 1-3), then a gap, then Dec 13, 14 and 15.
    for day in (1, 2, 3, 13, 14, 15):
        _answer(user_id, question, True, f"2026-12-{day:02d} 09:00:00")
    _answer(user_id, question, False, "2026-12-15 10:00:00")

    activity = _report(user_id)["activity"]
    by_date = {day["date"]: day for day in activity["days"]}
    assert by_date["2026-12-15"]["quiz_answers"] == 2
    assert by_date["2026-12-12"]["active"] is False
    assert activity["active_days"] == 3
    assert activity["current_streak"] == 3
    assert activity["longest_streak"] == 3


def test_streak_survives_until_today_is_over(client):
    user_id, auth = _register(client)
    question = _question(client, auth, _pursued_topic(client, auth))
    for day in (13, 14):
        _answer(user_id, question, True, f"2026-12-{day:02d} 09:00:00")
    assert _report(user_id)["activity"]["current_streak"] == 2


def test_streak_breaks_after_a_missed_day(client):
    user_id, auth = _register(client)
    question = _question(client, auth, _pursued_topic(client, auth))
    _answer(user_id, question, True, "2026-12-13 09:00:00")
    activity = _report(user_id)["activity"]
    assert activity["current_streak"] == 0
    assert activity["longest_streak"] == 1


def test_days_follow_the_learners_time_zone(client):
    user_id, auth = _register(client)
    question = _question(client, auth, _pursued_topic(client, auth))
    # 23:30 UTC on Dec 13 is 01:30 on Dec 14 for a learner at UTC+2.
    _answer(user_id, question, True, "2026-12-13 23:30:00")

    utc_days = {d["date"]: d["active"] for d in _report(user_id)["activity"]["days"]}
    local_days = {d["date"]: d["active"] for d in _report(user_id, tz_offset=-120)["activity"]["days"]}
    assert utc_days["2026-12-13"] and not utc_days["2026-12-14"]
    assert local_days["2026-12-14"] and not local_days["2026-12-13"]


def test_cards_marked_and_quick_checks_count_as_activity(client):
    user_id, auth = _register(client)
    document_id = _document(client, auth)
    client.patch(f"/api/documents/{document_id}/progress", json={"group_id": "g-mitosis", "status": "got_it"},
                 headers=auth)
    _set_timestamps("card_progress", user_id, "2026-12-10 08:00:00")
    _set_timestamps("document_position", user_id, "2026-12-10 08:00:00")
    _quick_check_answer(user_id, document_id, 0, True, "2026-12-11 08:00:00")

    by_date = {day["date"]: day for day in _report(user_id)["activity"]["days"]}
    assert by_date["2026-12-10"]["cards_marked"] == 1
    assert by_date["2026-12-10"]["materials_opened"] == 1
    assert by_date["2026-12-11"]["quick_check_answers"] == 1


# ---------------------------------------------------------------------------
# Accuracy
# ---------------------------------------------------------------------------


def test_accuracy_compares_this_week_with_last_week(client):
    user_id, auth = _register(client)
    question = _question(client, auth, _pursued_topic(client, auth))
    _answer(user_id, question, True, "2026-12-14 09:00:00")
    _answer(user_id, question, False, "2026-12-14 09:05:00")
    _answer(user_id, question, False, "2026-12-03 09:00:00")
    _answer(user_id, question, True, "2026-11-20 09:00:00")  # older than both weeks

    document_id = _document(client, auth)
    _quick_check_answer(user_id, document_id, 0, True, "2026-12-14 10:00:00", "topic")
    _quick_check_answer(user_id, document_id, 0, False, "2026-12-14 10:01:00", "review")

    accuracy = _report(user_id)["accuracy"]
    assert accuracy["this_week"]["quiz"] == {"answered": 2, "correct": 1}
    assert accuracy["previous_week"]["quiz"] == {"answered": 1, "correct": 0}
    quick = accuracy["this_week"]["quick_checks"]
    assert quick["answered"] == 2 and quick["correct"] == 1
    assert quick["by_context"]["topic"] == {"answered": 1, "correct": 1}
    assert quick["by_context"]["review"] == {"answered": 1, "correct": 0}
    assert quick["by_context"]["final"] == {"answered": 0, "correct": 0}


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------


def test_topics_show_movement_since_last_week_and_goal(client):
    user_id, auth = _register(client)
    topic_id = _pursued_topic(client, auth, goal=0.5)
    question = _question(client, auth, topic_id)
    _answer(user_id, question, False, "2026-12-01 09:00:00")  # last week: 0%
    _answer(user_id, question, True, "2026-12-14 09:00:00")
    _answer(user_id, question, True, "2026-12-15 09:00:00")

    [topic] = _report(user_id)["topics"]
    assert topic["topic_id"] == topic_id
    assert topic["mastery_week_ago"] == 0
    assert topic["status_week_ago"] == "learning"
    assert topic["mastery"] > 0.5
    assert topic["status"] == "improving"
    assert topic["answers_this_week"] == 2
    assert topic["goal_mastery"] == 0.5
    assert topic["goal_reached"] is True


def test_only_pursued_topics_are_listed(client):
    user_id, auth = _register(client)
    response = client.post("/topics", json={"name": f"Not mine {uuid.uuid4().hex[:6]}"}, headers=auth)
    assert response.status_code == 201
    assert _report(user_id)["topics"] == []


def test_compute_mastery_as_of_ignores_later_answers(client):
    user_id, auth = _register(client)
    topic_id = _pursued_topic(client, auth)
    question = _question(client, auth, topic_id)
    _answer(user_id, question, True, "2026-12-01 09:00:00")
    _answer(user_id, question, False, "2026-12-14 09:00:00")

    before = {t["topic_id"]: t for t in flask_app_module.compute_mastery(user_id, as_of="2026-12-09 00:00:00")}
    assert before[topic_id]["mastery"] == 1
    assert before[topic_id]["attempt_count"] == 1


# ---------------------------------------------------------------------------
# What to review
# ---------------------------------------------------------------------------


def test_review_lists_confused_and_saved_cards_by_title(client):
    user_id, auth = _register(client)
    document_id = _document(client, auth, title="Biology notes")
    client.patch(f"/api/documents/{document_id}/progress",
                 json={"group_id": "g-membranes", "status": "confused"}, headers=auth)
    client.patch(f"/api/documents/{document_id}/progress",
                 json={"group_id": "g-mitosis", "saved": True}, headers=auth)
    client.patch(f"/api/documents/{document_id}/progress",
                 json={"group_id": "g-organelles", "status": "got_it"}, headers=auth)

    review = _report(user_id)["review"]
    assert [card["title"] for card in review["confused_cards"]] == ["Membranes"]
    assert review["confused_cards"][0]["document_title"] == "Biology notes"
    assert [card["title"] for card in review["saved_cards"]] == ["Mitosis"]
    assert review["confused_total"] == 1 and review["saved_total"] == 1


def test_repeated_misses_only_lists_questions_still_wrong(client):
    user_id, auth = _register(client)
    topic_id = _pursued_topic(client, auth)
    still_wrong = _question(client, auth, topic_id, "Still wrong?")
    now_right = _question(client, auth, topic_id, "Now right?")
    once_wrong = _question(client, auth, topic_id, "Missed once?")
    for at in ("2026-12-10 09:00:00", "2026-12-11 09:00:00"):
        _answer(user_id, still_wrong, False, at)
        _answer(user_id, now_right, False, at)
    _answer(user_id, now_right, True, "2026-12-12 09:00:00")
    _answer(user_id, once_wrong, False, "2026-12-12 09:00:00")

    misses = _report(user_id)["review"]["repeated_misses"]
    assert [(m["question"], m["misses"], m["source"]) for m in misses] == [("Still wrong?", 2, "quiz")]


def test_repeated_quick_check_misses_skip_reported_questions(client):
    user_id, auth = _register(client)
    document_id = _document(client, auth, title="Cells deck")
    _set_quick_checks(document_id, [
        {"question": "Which organelle makes energy?", "options": ["A", "B"], "correct_index": 0,
         "explanation": "", "group_id": "g-organelles"},
        {"question": "A reported question", "options": ["A", "B"], "correct_index": 0,
         "explanation": "", "group_id": "g-organelles", "hidden": True},
    ])
    for index in (0, 1):
        _quick_check_answer(user_id, document_id, index, False, "2026-12-10 09:00:00")
        _quick_check_answer(user_id, document_id, index, False, "2026-12-11 09:00:00", "review")

    misses = _report(user_id)["review"]["repeated_misses"]
    assert [(m["question"], m["source"], m["topic_name"]) for m in misses] == [
        ("Which organelle makes energy?", "quick_check", "Cells deck")
    ]


# ---------------------------------------------------------------------------
# Materials and privacy
# ---------------------------------------------------------------------------


def test_materials_show_progress_and_whether_studied_this_week(client):
    user_id, auth = _register(client)
    recent = _document(client, auth, title="Recent")
    old = _document(client, auth, title="Old")
    client.patch(f"/api/documents/{recent}/progress", json={"group_id": "g-organelles", "status": "got_it"},
                 headers=auth)
    conn = _db()
    conn.execute("UPDATE documents SET last_studied_at = '2026-12-14 09:00:00' WHERE id = ?", (recent,))
    conn.execute("UPDATE documents SET last_studied_at = '2026-11-01 09:00:00' WHERE id = ?", (old,))
    conn.commit()
    conn.close()

    materials = {m["title"]: m for m in _report(user_id)["materials"]}
    assert materials["Recent"]["card_count"] == 3
    assert materials["Recent"]["understood_count"] == 1
    assert materials["Recent"]["studied_this_week"] is True
    assert materials["Old"]["studied_this_week"] is False


def test_report_never_includes_another_learners_data(client):
    user_id, auth = _register(client)
    other_id, other_auth = _register(client)
    question = _question(client, other_auth, _pursued_topic(client, other_auth))
    _answer(other_id, question, False, "2026-12-14 09:00:00")
    _answer(other_id, question, False, "2026-12-15 09:00:00")
    other_document = _document(client, other_auth)
    client.patch(f"/api/documents/{other_document}/progress",
                 json={"group_id": "g-membranes", "status": "confused"}, headers=other_auth)

    report = _report(user_id)
    assert report["activity"]["active_days"] == 0
    assert report["accuracy"]["this_week"]["quiz"]["answered"] == 0
    assert report["review"]["confused_cards"] == []
    assert report["review"]["repeated_misses"] == []
    assert report["materials"] == []


# ---------------------------------------------------------------------------
# PDF download
# ---------------------------------------------------------------------------


def _pdf_text(data):
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return pdf.page_count, "\n".join(page.get_text() for page in pdf)


def test_pdf_download_requires_login(client):
    assert client.get("/me/report.pdf").status_code == 401


def test_pdf_download_is_an_attachment_with_the_report(client):
    user_id, auth = _register(client)
    topic_id = _pursued_topic(client, auth)
    question = _question(client, auth, topic_id)
    _answer(user_id, question, True, "2026-12-14 09:00:00")
    document_id = _document(client, auth, title="Biology <notes> & more")
    client.patch(f"/api/documents/{document_id}/progress",
                 json={"group_id": "g-membranes", "status": "confused"}, headers=auth)

    response = client.get("/me/report.pdf?tz_offset=-120", headers=auth)
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    disposition = response.headers["Content-Disposition"]
    assert disposition.startswith("attachment;")
    assert 'filename="ahaia-weekly-report-' in disposition

    _, text = _pdf_text(response.data)
    assert "Weekly Learning Report" in text
    assert "Membranes" in text
    # Learner-written text is shown as typed, not interpreted as HTML.
    assert "Biology <notes> & more" in text


def test_pdf_flows_onto_more_pages_when_long(client):
    user_id, auth = _register(client)
    for i in range(40):
        _document(client, auth, title=f"Material number {i}")

    page_count, text = _pdf_text(_pdf_for(client, auth))
    assert page_count > 1
    assert "Material number 0" in text and "Material number 39" in text


def test_empty_account_still_gets_a_pdf(client):
    _, auth = _register(client)
    _, text = _pdf_text(_pdf_for(client, auth))
    assert "No materials uploaded yet." in text


def _pdf_for(client, auth):
    response = client.get("/me/report.pdf", headers=auth)
    assert response.status_code == 200
    return response.data
