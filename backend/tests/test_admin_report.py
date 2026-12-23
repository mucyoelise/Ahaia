import csv
import io
import os
import sqlite3
import sys
import tempfile
import unicodedata
import uuid

import pymupdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import admin_report  # noqa: E402
import app as flask_app_module  # noqa: E402
import make_admin  # noqa: E402

flask_app_module.app.config["TESTING"] = True


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _db():
    return sqlite3.connect(flask_app_module.DB_PATH)


def _register(client, tag=""):
    email = f"{tag}{uuid.uuid4().hex}@example.com"
    body = client.post("/auth/register", json={"email": email, "password": "testpass123"}).get_json()
    return {"id": body["user"]["id"], "email": email, "auth": {"Authorization": f"Bearer {body['token']}"}}


@pytest.fixture()
def admin(client):
    account = _register(client, "admin")
    conn = _db()
    assert make_admin.set_role(conn, account["email"], "admin")
    conn.close()
    return account


def _course(name=None):
    conn = _db()
    cursor = conn.execute("INSERT INTO topics (name) VALUES (?)", (name or f"Course {uuid.uuid4().hex[:8]}",))
    conn.commit()
    conn.close()
    return cursor.lastrowid


def _take(client, student, course_id):
    response = client.post("/me/topics", json={"topic_id": course_id}, headers=student["auth"])
    assert response.status_code == 201


def _answer(student, course_id, correct, at="2026-12-10 12:00:00"):
    conn = _db()
    question_id = conn.execute("INSERT INTO questions (text, topic_id) VALUES ('Q', ?)", (course_id,)).lastrowid
    option_id = conn.execute(
        "INSERT INTO options (question_id, text, is_correct) VALUES (?, 'A', ?)", (question_id, int(correct))
    ).lastrowid
    conn.execute(
        "INSERT INTO attempts (user_id, question_id, selected_option_id, is_correct, time_spent_ms, created_at)"
        " VALUES (?, ?, ?, ?, 1000, ?)",
        (student["id"], question_id, option_id, int(correct), at),
    )
    conn.commit()
    conn.close()


def _get(client, admin, **filters):
    response = client.get("/admin/report", query_string=filters, headers=admin["auth"])
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def _emails(report):
    return {s["email"] for s in report["students"]}


@pytest.mark.parametrize("path", ["/admin/report", "/admin/report.pdf", "/admin/report.csv"])
def test_only_admins_get_in(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers=_register(client)["auth"]).status_code == 403


def test_registering_cannot_make_an_admin(client):
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "x", "role": "admin"}
    )
    auth = {"Authorization": f"Bearer {response.get_json()['token']}"}
    assert client.get("/auth/me", headers=auth).get_json()["role"] == "learner"
    assert client.get("/admin/report", headers=auth).status_code == 403


def test_revoking_works_on_an_existing_session(client, admin):
    conn = _db()
    make_admin.set_role(conn, admin["email"], "learner")
    conn.close()
    assert client.get("/admin/report", headers=admin["auth"]).status_code == 403


def test_login_returns_the_role(client, admin):
    body = client.post("/auth/login", json={"email": admin["email"], "password": "testpass123"}).get_json()
    assert body["user"]["role"] == "admin"


def test_create_admin_can_log_in(client):
    email = f"{uuid.uuid4().hex}@example.com"
    conn = _db()
    make_admin.create_admin(conn, email, "long-enough")
    conn.close()
    response = client.post("/auth/login", json={"email": email, "password": "long-enough"})
    assert response.get_json()["user"]["role"] == "admin"


def test_course_filter_covers_every_way_of_taking_it(client, admin):
    course, other = _course(), _course()
    added, answered, filed, elsewhere = (_register(client) for _ in range(4))
    _take(client, added, course)
    _answer(answered, course, True)
    conn = _db()
    conn.execute(
        "INSERT INTO documents (user_id, title, source_type, layout, content_hash, topic_id)"
        " VALUES (?, 'Notes', 'text', 'prose', 'h', ?)",
        (filed["id"], course),
    )
    conn.commit()
    conn.close()
    _take(client, elsewhere, other)
    report = _get(client, admin, topic_id=course)
    assert _emails(report) == {added["email"], answered["email"], filed["email"]}
    assert [c["topic_id"] for c in report["courses"]] == [course]


def test_numbers_are_limited_to_the_selected_course(client, admin):
    course, other = _course(), _course()
    student = _register(client)
    _answer(student, course, True)
    _answer(student, course, False)
    _answer(student, other, False)
    row = _get(client, admin, topic_id=course)["students"][0]
    assert (row["answered"], row["correct"], row["accuracy"]) == (2, 1, 50)
    everything = _get(client, admin, search=student["email"])["students"][0]
    assert (everything["answered"], everything["accuracy"], len(everything["courses"])) == (3, 33, 2)


def test_only_course_leaves_out_students_with_other_courses(client, admin):
    course, other = _course(), _course()
    single, both = _register(client), _register(client)
    _take(client, single, course)
    _take(client, both, course)
    _take(client, both, other)
    assert _emails(_get(client, admin, topic_id=course)) == {single["email"], both["email"]}
    assert _emails(_get(client, admin, topic_id=course, only_course=1)) == {single["email"]}


def test_period_uses_the_admins_calendar_days(client, admin):
    course = _course()
    student = _register(client)
    _answer(student, course, True, at="2026-12-09 22:30:00")  # already the 10th in UTC+2
    day = {"topic_id": course, "start": "2026-12-10", "end": "2026-12-10"}
    assert _get(client, admin, **day)["summary"]["answered"] == 0
    assert _get(client, admin, **day, tz_offset=-120)["summary"]["answered"] == 1


def test_activity_filter_and_mastery_as_of_the_period_end(client, admin):
    course = _course()
    student = _register(client)
    _answer(student, course, True, at="2026-12-10 12:00:00")
    before = {"topic_id": course, "end": "2026-12-09"}
    assert _emails(_get(client, admin, **before, activity="active")) == set()
    row = _get(client, admin, **before, activity="inactive")["students"][0]
    assert (row["status"], row["mastery"], row["last_active_at"]) == ("not_started", None, None)
    assert _emails(_get(client, admin, topic_id=course, activity="active")) == {student["email"]}


def test_status_filter(client, admin):
    course = _course()
    strong, weak = _register(client), _register(client)
    for _ in range(5):
        _answer(strong, course, True)
    _answer(weak, course, False)
    report = _get(client, admin, topic_id=course, status="mastered")
    assert _emails(report) == {strong["email"]}
    assert report["courses"][0]["mastered"] == 1


def test_admins_are_not_students(client, admin):
    assert admin["email"] not in _emails(_get(client, admin))


@pytest.mark.parametrize(
    "filters",
    [
        {"topic_id": "999999"}, {"topic_id": "abc"}, {"status": "mastered"}, {"only_course": "1"},
        {"activity": "sometimes"}, {"start": "10/12/2026"}, {"start": "2026-12-10", "end": "2026-12-01"},
        {"end": "9999-12-31"},
    ],
)
@pytest.mark.parametrize("path", ["/admin/report", "/admin/report.pdf"])
def test_bad_filters_are_refused_not_ignored(client, admin, path, filters):
    response = client.get(path, query_string=filters, headers=admin["auth"])
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_csv_neutralises_formulas(client, admin):
    course = _course(f"=1+1 {uuid.uuid4().hex[:6]}")
    student = _register(client, "=cmd")
    _take(client, student, course)
    response = client.get("/admin/report.csv", query_string={"topic_id": course}, headers=admin["auth"])
    rows = list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))
    assert rows[0]["Email"] == f"'{student['email']}"
    assert rows[0]["Courses"].startswith("'=1+1")


def test_pdf_lists_every_student_across_pages(client, admin):
    course = _course(f"<b>Software</b> {uuid.uuid4().hex[:6]}")
    conn = _db()
    emails = [f"s{i:03d}-{uuid.uuid4().hex[:6]}@example.com" for i in range(120)]
    for email in emails:
        user_id = conn.execute("INSERT INTO users (email, password_hash) VALUES (?, 'x')", (email,)).lastrowid
        conn.execute("INSERT INTO user_topics (user_id, topic_id) VALUES (?, ?)", (user_id, course))
    conn.commit()
    conn.close()
    response = client.get("/admin/report.pdf", query_string={"topic_id": course}, headers=admin["auth"])
    assert response.data.startswith(b"%PDF")
    pdf = pymupdf.open(stream=response.data)
    # NFKC: the PDF font draws "ff" as one ligature character.
    text = unicodedata.normalize("NFKC", "".join("".join(page.get_text().split()) for page in pdf))
    assert pdf.page_count > 1
    assert "<b>Software</b>" in text
    assert all(email in text for email in emails)


def test_pdf_keeps_every_column_on_the_page_with_a_long_email(client, admin):
    course = _course()
    student = _register(client, "a.very.long.student.address." * 3)
    _take(client, student, course)
    response = client.get("/admin/report.pdf", query_string={"topic_id": course}, headers=admin["auth"])
    page = pymupdf.open(stream=response.data)[0]
    header = page.search_for("Last active")[0]
    assert header.x1 < page.rect.width - 36


def test_title_and_filters_follow_the_filtering(client, admin):
    assert _get(client, admin)["title"] == "All Courses Student Report"
    name = f"Course {uuid.uuid4().hex[:8]}"
    course = _course(name)
    assert _get(client, admin, topic_id=course)["title"] == f"{name} Student Report"
    report = _get(
        client, admin, topic_id=course, only_course=1, status="mastered", activity="active",
        search="ada", start="2026-12-01", end="2026-12-10",
    )
    assert report["title"] == (
        f'{name} Student Report - No other course, Mastered, Active, Email contains "ada", 01 Dec 2026 to 10 Dec 2026'
    )
    assert {f["label"]: f["value"] for f in report["applied_filters"]} == {
        "Course": name, "Students included": "Taking no other course", "Status in course": "Mastered",
        "Period": "01 Dec 2026 to 10 Dec 2026", "Activity in period": "Active only", "Student email": 'Contains "ada"',
    }


def test_pdf_has_logo_site_name_title_and_records(client, admin):
    name = f"Course {uuid.uuid4().hex[:8]}"
    course = _course(name)
    student = _register(client)
    _take(client, student, course)
    response = client.get("/admin/report.pdf", query_string={"topic_id": course}, headers=admin["auth"])
    page = pymupdf.open(stream=response.data)[0]
    text = unicodedata.normalize("NFKC", " ".join(page.get_text().split()))
    assert text.startswith("Ahaia")
    assert f"{name} Student Report" in text
    assert "Student records (1)" in text
    logo = page.get_pixmap(clip=pymupdf.Rect(40, 40, 75, 75))
    assert logo.color_count() > 2  # drawn, not blank


def test_filename_is_safe():
    report = {"generated_at": "2026-12-23 10:00:00", "filters": {"course": {"topic_id": 7, "name": 'C++ "Intro"/é'}}}
    assert admin_report.filename(report, "csv") == "ahaia-admin-report-c-intro-2026-12-23.csv"
    report["filters"]["course"]["name"] = "数学"
    assert admin_report.filename(report, "pdf") == "ahaia-admin-report-course-7-2026-12-23.pdf"
