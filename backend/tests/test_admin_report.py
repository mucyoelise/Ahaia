import os
import sqlite3
import sys
import tempfile
import uuid
from datetime import date

import pymupdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import admin_pdf  # noqa: E402
import admin_report  # noqa: E402
import app as flask_app_module  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(flask_app_module, "DB_PATH", str(tmp_path / "admin.db"))
    flask_app_module.init_db()
    return flask_app_module.app.test_client()


def _sql(statement, params=()):
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    row_id = conn.execute(statement, params).lastrowid
    conn.commit()
    conn.close()
    return row_id


def _register(client, admin=False, **names):
    email = f"{uuid.uuid4().hex}@example.com"
    body = client.post("/auth/register", json={"email": email, "password": "testpass123", **names}).get_json()
    if admin:
        _sql("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))
    return email, {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


def _report(client, headers, **args):
    response = client.get("/admin/report", query_string=args, headers=headers)
    assert response.status_code == 200
    return response.get_json()


def _pdf_text(data):
    with pymupdf.open("pdf", data) as pdf:
        return " ".join(" ".join(page.get_text() for page in pdf).split())


@pytest.mark.parametrize("path", ["/admin/report", "/admin/report.pdf"])
def test_only_admins_can_open_the_report(client, path):
    _, learner, _ = _register(client)
    email, admin, _ = _register(client, admin=True)
    assert client.get(path).status_code == 401
    assert client.get(path, headers=learner).status_code == 403
    assert client.get(path, headers=admin).status_code == 200
    _sql("UPDATE users SET is_admin = 0 WHERE email = ?", (email,))
    assert client.get(path, headers=admin).status_code == 403


def test_nobody_can_make_themselves_admin(client):
    _, headers, _ = _register(client, is_admin=True)
    assert client.put("/auth/me", json={"first_name": "A", "is_admin": True}, headers=headers).status_code == 200
    assert client.get("/auth/me", headers=headers).get_json()["is_admin"] is False


def test_report_has_topics_materials_and_log(client):
    _, admin, _ = _register(client, admin=True)
    email, learner, user_id = _register(client, first_name="Aline", last_name="Uwase")
    topic_id = client.post("/me/topics", json={"name": "Biology"}, headers=learner).get_json()["topic"]["id"]
    chunked = client.post("/api/documents/chunk", json={"text": "# Cells\n\nCells are the basic unit of all life."}).get_json()
    saved = client.post("/api/documents", json={**chunked, "topic_id": topic_id}, headers=learner)
    assert saved.status_code == 201
    question = _sql("INSERT INTO questions (text, topic_id) VALUES ('What is a cell?', ?)", (topic_id,))
    for correct in (1, 0):
        _sql(
            "INSERT INTO attempts (user_id, question_id, selected_option_id, is_correct, time_spent_ms) VALUES (?, ?, 1, ?, 5)",
            (user_id, question, correct),
        )
    client.post("/auth/login", json={"email": email, "password": "testpass123"})

    report = _report(client, admin)
    aline = next(person for person in report["learners"] if person["email"] == email)
    assert aline["name"] == "Aline Uwase"
    assert (aline["answers"], aline["correct_answers"], len(aline["materials"])) == (2, 1, 1)
    assert [(t["name"], t["state"], t["answers"]) for t in aline["topics"]] == [("Biology", "active", 2)]
    assert [(t["name"], t["learners"], t["materials"]) for t in report["topics"]] == [("Biology", 1, 1)]
    assert report["period"]["sign_ins"] == 1
    actions = {(entry["user"], entry["action"]) for entry in report["activity"]}
    for action in ("joined", "signed_in", "topic_added", "uploaded", "quiz_right", "quiz_wrong"):
        assert ("Aline Uwase", admin_report.ACTION_LABELS[action]) in actions
    assert "password" not in str(report)

    pdf = client.get("/admin/report.pdf", headers=admin)
    assert pdf.mimetype == "application/pdf"
    text = _pdf_text(pdf.data)
    for expected in ("Aline Uwase", "Biology", "What is a cell?", "Activity log", "Page 1 of"):
        assert expected in text
    assert admin_report.ACTION_LABELS["report"] in {e["action"] for e in _report(client, admin)["activity"]}


def test_dates_are_whole_days_in_the_admins_time_zone(client):
    _, admin, user_id = _register(client, admin=True)
    _sql("UPDATE users SET created_at = '2020-01-01 00:00:00'")
    # 22:30 UTC on 4 March is 00:30 on 5 March in Kigali (UTC+2).
    _sql("INSERT INTO activity_log (user_id, action, created_at) VALUES (?, 'signed_in', '2026-03-04 22:30:00')", (user_id,))

    on_the_5th = _report(client, admin, offset=120, **{"from": "2026-03-05", "to": "2026-03-05"})
    assert [entry["at"] for entry in on_the_5th["activity"]] == ["2026-03-05 00:30"]
    assert on_the_5th["period"]["sign_ins"] == 1
    assert _report(client, admin, offset=120, to="2026-03-04")["period"]["sign_ins"] == 0
    assert _report(client, admin, offset=0, to="2026-03-04")["period"]["sign_ins"] == 1


@pytest.mark.parametrize("args", [{"from": "soon"}, {"from": "2026-02-02", "to": "2026-02-01"}, {"offset": "9999"}])
def test_bad_options_are_refused(client, args):
    _, admin, _ = _register(client, admin=True)
    assert client.get("/admin/report", query_string=args, headers=admin).status_code == 400


def test_pdf_shows_text_as_typed_and_says_when_the_log_is_cut(client):
    _, _, user_id = _register(client, first_name="<b>Eve</b>")
    _sql("UPDATE users SET created_at = '2021-01-01 00:00:00'")
    for _ in range(80):
        _sql("INSERT INTO activity_log (user_id, action) VALUES (?, 'signed_in')", (user_id,))
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    report = admin_report.build_report(conn, flask_app_module.compute_mastery, start=date(2020, 1, 1), log_limit=70)
    conn.close()
    text = _pdf_text(admin_pdf.render_pdf(report))
    assert "<b>Eve</b>" in text
    assert "Newest 70 of 81 entries" in text
    assert text.count("Signed in") == 70
