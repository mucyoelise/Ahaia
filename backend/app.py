from flask import Flask, Response, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
import sqlite3
import os
import threading
import time
from functools import wraps
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

# Load backend/.env before anything reads os.environ — LLM_PROVIDER/LLM_API_KEY
# (step 5) live there, and nothing else in this app loaded .env until now.
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from extraction import extract_document, ExtractionError, MAX_UPLOAD_BYTES
from chunking import chunk_extracted, chunk_pasted_text
import admin_pdf
import admin_report
import documents_store as docstore
import learner_topics
import learning_report
import learning_report_pdf
import profiles
import quiz_bank
import rechunk
from chunking.ids import has_stable_ids
from chunking.merging import merge_plan
from llm.jobs import regenerate_quick_check
from llm import get_provider, start_enhancement_job, start_enhancement_jobs, get_job_status, request_explain_simpler, explain_simpler_for_text

MASTERY_DECAY = 0.8
MASTERY_IMPROVING_THRESHOLD = 0.5
MASTERY_THRESHOLD = 0.8
MASTERED_ATTEMPT_COUNT = 5
MASTERY_ATTEMPT_LIMIT = 10
ADMIN_PAGE_LOG_LIMIT = 200
ADMIN_PDF_LOG_LIMIT = 2000  # about ten seconds to draw

app = Flask(__name__)
CORS(app)
# A little above MAX_UPLOAD_BYTES so our own "file_too_large" message (with its friendlier
# wording) wins over Flask's generic 413 for files only slightly over the limit.
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 1024
# `or`, not a .get() default: .env.example ships these as blank lines ("DB_PATH="),
# which load as empty strings — and sqlite3.connect("") silently opens a throwaway
# temporary database on every connection.
SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-secret-key"
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
# A relative DB_PATH is resolved against backend/, not whatever folder the server
# happened to be started from, so everyone gets the same database file.
DB_PATH = os.path.join(BACKEND_DIR, os.environ.get("DB_PATH") or "quiz_app.db")
token_serializer = URLSafeTimedSerializer(SECRET_KEY)


# Database setup
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Create tables if they don't exist
    c.execute(
        """
    CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY,
        name TEXT UNIQUE NOT NULL
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        topic_id INTEGER,
        image_path TEXT,
        lecture_reference TEXT,
        FOREIGN KEY (topic_id) REFERENCES topics (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS options (
        id INTEGER PRIMARY KEY,
        question_id INTEGER NOT NULL,
        text TEXT NOT NULL,
        is_correct BOOLEAN NOT NULL,
        explanation TEXT,
        FOREIGN KEY (question_id) REFERENCES questions (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS user_stats (
        id INTEGER PRIMARY KEY,
        question_id INTEGER NOT NULL,
        correct_attempts INTEGER DEFAULT 0,
        incorrect_attempts INTEGER DEFAULT 0,
        last_attempt_date TEXT,
        FOREIGN KEY (question_id) REFERENCES questions (id)
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """
    )

    c.execute(
        """
    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        selected_option_id INTEGER NOT NULL,
        is_correct BOOLEAN NOT NULL,
        time_spent_ms INTEGER NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (id),
        FOREIGN KEY (question_id) REFERENCES questions (id),
        FOREIGN KEY (selected_option_id) REFERENCES options (id)
    )
    """
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user_question ON attempts (user_id, question_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user_created ON attempts (user_id, created_at)")

    conn.commit()

    # Additive only — never touches the tables/data above (see documents_store.py).
    docstore.init_documents_tables(conn)
    learner_topics.init_learner_topic_tables(conn, docstore._ensure_column)
    quiz_bank.init_quiz_bank(conn, docstore._ensure_column)
    profiles.init_profile_columns(conn, docstore._ensure_column)
    admin_report.init_activity_log(conn)

    conn.close()


init_db()


def get_token_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data = token_serializer.loads(header[7:], max_age=60 * 60 * 24 * 30)
    except (BadSignature, SignatureExpired):
        return None
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    user = conn.execute("SELECT id, email, created_at FROM users WHERE id = ?", (data.get("user_id"),)).fetchone()
    conn.close()
    return dict(user) if user else None


def require_user(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        user = get_token_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        return function(user, *args, **kwargs)
    return wrapped


def require_admin(function):
    @wraps(function)
    @require_user
    def wrapped(user, *args, **kwargs):
        # Read from the database every time, so removing access takes effect at once.
        conn = sqlite3.connect(DB_PATH)
        allowed = admin_report.is_admin(conn, user["id"])
        conn.close()
        if not allowed:
            return jsonify({"error": "This page is for administrators only."}), 403
        return function(user, *args, **kwargs)
    return wrapped


def compute_mastery(user_id, as_of=None):
    """Mastery per topic. With `as_of` (a UTC "YYYY-MM-DD HH:MM:SS" string), only
    answers given before that moment count: the weekly report uses it to show
    how each topic has moved since last week."""
    before = "AND a.created_at < ?" if as_of else ""
    qc_before = "AND qa.created_at < ?" if as_of else ""
    params = (user_id, as_of, user_id, as_of) if as_of else (user_id, user_id)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # Two kinds of evidence, merged into one newest-first history per topic:
    #  - answers to quiz-bank questions on /quizzes (`attempts`)
    #  - quick-check answers inside uploaded materials, for documents the learner
    #    filed under a topic (`quick_check_attempts` -> documents.topic_id)
    rows = conn.execute(
        f"""
        SELECT 'quiz' AS source, a.id AS row_id, a.is_correct AS is_correct,
               a.created_at AS created_at, COALESCE(q.topic_id, a.kept_topic_id) AS topic_id
        FROM attempts a
        LEFT JOIN questions q ON a.question_id = q.id
        WHERE a.user_id = ?
          -- Left out: answers about a removed topic, or about material that isn't filed.
          AND (q.topic_id IS NOT NULL OR a.kept_topic_id IS NOT NULL OR (q.id IS NOT NULL AND q.document_id IS NULL))
          {before}
        UNION ALL
        SELECT 'quick_check' AS source, qa.id, qa.is_correct, qa.created_at, d.topic_id
        FROM quick_check_attempts qa
        JOIN documents d ON d.id = qa.document_id AND d.user_id = qa.user_id
        WHERE qa.user_id = ? AND d.topic_id IS NOT NULL {qc_before}
        ORDER BY created_at DESC, row_id DESC
        """,
        params,
    ).fetchall()
    topics = {
        row["id"]: {
            "topic_id": row["id"],
            "name": row["name"],
            "attempts": [],
        }
        for row in conn.execute("SELECT id, name FROM topics").fetchall()
    }
    conn.close()

    for row in rows:
        topic = topics.setdefault(
            row["topic_id"],
            {"topic_id": row["topic_id"], "name": "Uncategorized", "attempts": []},
        )
        topic["attempts"].append(row)

    result = []
    for topic in topics.values():
        attempts = topic["attempts"]
        attempt_count = len(attempts)
        quick_check_count = sum(1 for row in attempts if row["source"] == "quick_check")
        correct_count = sum(row["is_correct"] for row in attempts)
        mastery = None
        last_attempt_at = None
        status = "not_started"
        if attempts:
            recent_attempts = attempts[:MASTERY_ATTEMPT_LIMIT]
            weighted_correct = sum(
                (MASTERY_DECAY ** index) * row["is_correct"]
                for index, row in enumerate(recent_attempts)
            )
            weight_total = sum(MASTERY_DECAY ** index for index in range(len(recent_attempts)))
            mastery = weighted_correct / weight_total
            last_attempt_at = attempts[0]["created_at"]
            if mastery >= MASTERY_THRESHOLD and attempt_count >= MASTERED_ATTEMPT_COUNT:
                status = "mastered"
            elif mastery >= MASTERY_IMPROVING_THRESHOLD:
                status = "improving"
            else:
                status = "learning"

        result.append({
            "topic_id": topic["topic_id"],
            "name": topic["name"],
            "mastery": mastery,
            "status": status,
            "attempt_count": attempt_count,
            "quiz_attempt_count": attempt_count - quick_check_count,
            "quick_check_count": quick_check_count,
            "correct_count": correct_count,
            "last_attempt_at": last_attempt_at,
        })

    status_order = {"learning": 0, "improving": 1, "mastered": 2, "not_started": 3}
    return sorted(result, key=lambda topic: (
        status_order[topic["status"]],
        topic["mastery"] if topic["mastery"] is not None else 0,
    ))


@app.route("/auth/register", methods=["POST"])
def register():
    data = request.json or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400
    try:
        first_name = profiles.clean_name(data.get("first_name"), "First name")
        last_name = profiles.clean_name(data.get("last_name"), "Last name")
    except profiles.ProfileError as error:
        return jsonify({"error": str(error)}), 400

    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.execute(
            "INSERT INTO users (email, password_hash, first_name, last_name) VALUES (?, ?, ?, ?)",
            (email, generate_password_hash(password), first_name, last_name),
        )
        conn.commit()
        user_id = cursor.lastrowid
        user = profiles.public_user(conn, user_id)
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Email already registered"}), 400
    conn.close()
    return jsonify({
        "token": token_serializer.dumps({"user_id": user_id}),
        "user": user,
    }), 201


@app.route("/auth/login", methods=["POST"])
def login():
    data = request.json or {}
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT id, password_hash FROM users WHERE email = ?", (data.get("email", "").strip().lower(),)
    ).fetchone()
    if not row or not check_password_hash(row[1], data.get("password", "")):
        conn.close()
        return jsonify({"error": "Invalid email or password"}), 401
    user = profiles.public_user(conn, row[0])
    admin_report.record(conn, row[0], "signed_in")
    conn.close()
    return jsonify({
        "token": token_serializer.dumps({"user_id": user["id"]}),
        "user": user,
    })


@app.route("/auth/me", methods=["GET"])
@require_user
def me(user):
    return _profile_response(user["id"])


def _profile_response(user_id, change=None):
    """Runs `change(conn)`, if given, and answers with the user as it is now."""
    conn = sqlite3.connect(DB_PATH)
    try:
        if change:
            change(conn)
        return jsonify(profiles.public_user(conn, user_id))
    finally:
        conn.close()


@app.route("/auth/me", methods=["PUT"])
@require_user
def update_me(user):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "First name is required."}), 400
    try:
        first_name = profiles.clean_name(data.get("first_name"), "First name")
        last_name = profiles.clean_name(data.get("last_name"), "Last name")
    except profiles.ProfileError as error:
        return jsonify({"error": str(error)}), 400
    if not first_name:
        return jsonify({"error": "First name is required."}), 400
    return _profile_response(user["id"], lambda conn: profiles.update_names(conn, user["id"], first_name, last_name))


@app.route("/auth/me/photo", methods=["PUT"])
@require_user
def upload_my_photo(user):
    file = request.files.get("photo")
    if not file:
        return jsonify({"error": "Choose a photo to upload."}), 400
    try:
        photo = profiles.prepare_photo(file.read(profiles.MAX_PHOTO_BYTES + 1))
    except profiles.ProfileError as error:
        return jsonify({"error": str(error)}), 400
    return _profile_response(user["id"], lambda conn: profiles.set_photo(conn, user["id"], photo))


@app.route("/auth/me/photo", methods=["DELETE"])
@require_user
def delete_my_photo(user):
    return _profile_response(user["id"], lambda conn: profiles.set_photo(conn, user["id"], None))


def _admin_report(log_limit, downloaded_by=None):
    options = admin_report.parse_options(request.args)
    conn = sqlite3.connect(DB_PATH)
    try:
        if downloaded_by is not None:
            admin_report.record(conn, downloaded_by, "report")
        return admin_report.build_report(conn, compute_mastery, log_limit=log_limit, **options)
    finally:
        conn.close()


@app.route("/admin/report", methods=["GET"])
@require_admin
def get_admin_report(_user):
    try:
        return jsonify(_admin_report(ADMIN_PAGE_LOG_LIMIT))
    except admin_report.ReportError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/admin/report.pdf", methods=["GET"])
@require_admin
def download_admin_report(user):
    try:
        report = _admin_report(ADMIN_PDF_LOG_LIMIT, downloaded_by=user["id"])
    except admin_report.ReportError as error:
        return jsonify({"error": str(error)}), 400
    return Response(
        admin_pdf.render_pdf(report),
        mimetype="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="ahaia-report.pdf"', "Cache-Control": "no-store"},
    )


@app.route("/knowledge-map", methods=["GET"])
@require_user
def knowledge_map(user):
    return jsonify({"topics": compute_mastery(user["id"])})


@app.route("/me/report", methods=["GET"])
@require_user
def my_weekly_report(user):
    """The learner's weekly learning report (see learning_report.py). `tz_offset` is
    the browser's Date.getTimezoneOffset(), so days match the learner's own calendar."""
    return jsonify(_build_my_report(user))


@app.route("/me/report.pdf", methods=["GET"])
@require_user
def download_my_weekly_report(user):
    """The same report as a PDF download (see learning_report_pdf.py)."""
    report = _build_my_report(user)
    return Response(
        learning_report_pdf.render_pdf(report, user["email"]),
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{learning_report_pdf.filename(report)}"',
            "Cache-Control": "no-store",
        },
    )


def _build_my_report(user):
    tz_offset = learning_report.parse_tz_offset(request.args.get("tz_offset"))
    conn = sqlite3.connect(DB_PATH)
    try:
        return learning_report.build_report(conn, user["id"], compute_mastery, tz_offset)
    finally:
        conn.close()


# Topics this learner is currently pursuing (see learner_topics.py)
def _topic_error(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_topic_changes(payload: dict):
    """Returns (changes, error_message). Only fields the learner may set are accepted."""
    changes = {}
    if "state" in payload:
        if payload["state"] not in learner_topics.STATES:
            return None, "state must be active, paused or completed."
        changes["state"] = payload["state"]
    if "pinned" in payload:
        if not isinstance(payload["pinned"], bool):
            return None, "pinned must be true or false."
        changes["pinned"] = int(payload["pinned"])
    if "goal_mastery" in payload:
        goal = payload["goal_mastery"]
        if goal is not None and (isinstance(goal, bool) or not isinstance(goal, (int, float)) or not 0 < goal <= 1):
            return None, "goal_mastery must be between 0 and 1, or null."
        changes["goal_mastery"] = goal
    if "target_date" in payload:
        target = payload["target_date"]
        if target is not None:
            try:
                time.strptime(str(target), "%Y-%m-%d")
            except ValueError:
                return None, "target_date must be YYYY-MM-DD, or null."
        changes["target_date"] = target
    return changes, None


@app.route("/me/topics", methods=["GET"])
@require_user
def list_my_topics(user):
    state = request.args.get("state")
    if state and state not in learner_topics.STATES:
        return _topic_error("invalid_state", "state must be active, paused or completed.", 400)
    mastery_by_topic = {row["topic_id"]: row for row in compute_mastery(user["id"])}
    conn = sqlite3.connect(DB_PATH)
    topics = learner_topics.list_pursued_topics(conn, user["id"], mastery_by_topic, state)
    conn.close()
    return jsonify({"topics": topics})


@app.route("/me/topics", methods=["POST"])
@require_user
def pursue_my_topic(user):
    """Start pursuing an existing topic ({"topic_id"}) or a new one ({"name"},
    reusing an existing topic with the same name if there is one)."""
    payload = request.json or {}
    conn = sqlite3.connect(DB_PATH)
    if payload.get("name") is not None:
        name = learner_topics.normalize_topic_name(payload["name"])
        if not name or len(name) > learner_topics.MAX_TOPIC_NAME_LENGTH:
            conn.close()
            return _topic_error(
                "invalid_name", f"Topic name must be 1-{learner_topics.MAX_TOPIC_NAME_LENGTH} characters.", 400
            )
        topic, _ = learner_topics.find_or_create_topic(conn, name)
    else:
        topic_id = payload.get("topic_id")
        row = (
            conn.execute("SELECT id, name FROM topics WHERE id = ?", (topic_id,)).fetchone()
            if _is_int(topic_id)
            else None
        )
        if not row:
            conn.close()
            return _topic_error("invalid_topic", "That topic doesn't exist.", 400)
        topic = {"id": row[0], "name": row[1]}

    added = learner_topics.pursue_topic(conn, user["id"], topic["id"])
    conn.close()
    return jsonify({"topic": topic, "added": added}), 201 if added else 200


@app.route("/me/topics/order", methods=["PUT"])
@require_user
def reorder_my_topics(user):
    topic_ids = (request.json or {}).get("topic_ids")
    if not isinstance(topic_ids, list) or not all(_is_int(t) for t in topic_ids):
        return _topic_error("invalid_order", "topic_ids must be a list of topic ids.", 400)
    conn = sqlite3.connect(DB_PATH)
    learner_topics.reorder_pursued_topics(conn, user["id"], topic_ids)
    conn.close()
    return jsonify({"ok": True})


@app.route("/me/topics/<int:topic_id>", methods=["PATCH"])
@require_user
def update_my_topic(user, topic_id):
    changes, error = _validate_topic_changes(request.json or {})
    if error:
        return _topic_error("invalid_field", error, 400)
    conn = sqlite3.connect(DB_PATH)
    ok = learner_topics.update_pursued_topic(conn, user["id"], topic_id, changes)
    conn.close()
    if not ok:
        return _topic_error("not_found", "You're not pursuing that topic.", 404)
    return jsonify({"ok": True})


@app.route("/me/topics/<int:topic_id>", methods=["DELETE"])
@require_user
def stop_my_topic(user, topic_id):
    conn = sqlite3.connect(DB_PATH)
    ok = learner_topics.stop_pursuing(conn, user["id"], topic_id)
    conn.close()
    if not ok:
        return _topic_error("not_found", "You're not pursuing that topic.", 404)
    return jsonify({"ok": True})


# Routes for topics
@app.route("/topics", methods=["GET"])
def get_topics():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM topics")
    topics = [dict(row) for row in c.fetchall()]
    conn.close()
    return jsonify(topics)


@app.route("/topics", methods=["POST"])
@require_user
def add_topic(user):
    name = learner_topics.normalize_topic_name((request.json or {}).get("name"))
    if not name or len(name) > learner_topics.MAX_TOPIC_NAME_LENGTH:
        return jsonify({"error": f"Topic name must be 1-{learner_topics.MAX_TOPIC_NAME_LENGTH} characters"}), 400
    conn = sqlite3.connect(DB_PATH)
    topic, created = learner_topics.find_or_create_topic(conn, name)
    conn.close()
    if not created:
        return jsonify({"error": "Topic already exists", "topic": topic}), 400
    return jsonify(topic), 201


# Routes for questions
def _topic_filter():
    """The optional ?topic_id=. An unusable value matches no topic, never all of them."""
    raw = request.args.get("topic_id")
    if not raw:
        return None
    return int(raw) if raw.isdecimal() else -1


@app.route("/questions", methods=["GET"])
@require_user
def get_questions(user):
    conn = sqlite3.connect(DB_PATH)
    questions = quiz_bank.list_questions(conn, user["id"], _topic_filter())
    conn.close()
    return jsonify(questions)


@app.route("/questions", methods=["POST"])
@require_user
def add_question(user):
    question_data = request.json

    conn = sqlite3.connect(DB_PATH)
    # Questions are only ever offered by topic, so one without a topic would be lost.
    topic_id = question_data.get("topic_id")
    if not _is_int(topic_id) or not learner_topics.topic_exists(conn, topic_id):
        conn.close()
        return jsonify({"error": "Choose a topic for this question."}), 400
    c = conn.cursor()

    try:
        # Insert question
        c.execute(
            """
        INSERT INTO questions (text, topic_id, image_path, lecture_reference)
        VALUES (?, ?, ?, ?)
        """,
            (
                question_data["text"],
                topic_id,
                question_data.get("image_path"),
                question_data.get("lecture_reference"),
            ),
        )

        question_id = c.lastrowid

        # Insert options
        for option in question_data["options"]:
            c.execute(
                """
            INSERT INTO options (question_id, text, is_correct, explanation)
            VALUES (?, ?, ?, ?)
            """,
                (
                    question_id,
                    option["text"],
                    option["is_correct"],
                    option.get("explanation"),
                ),
            )

        conn.commit()
        conn.close()

        return (
            jsonify({"id": question_id, "message": "Question added successfully"}),
            201,
        )

    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"error": str(e)}), 400


@app.route("/quiz/topics", methods=["GET"])
@require_user
def get_quiz_topics(user):
    """What the Quizzes page offers: the topics this learner is pursuing, in their own
    order (pinned first), with how many questions each has for them."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    counts = quiz_bank.count_by_topic(conn, user["id"])
    topics = [
        {
            "topic_id": topic["topic_id"],
            "name": topic["name"],
            "pinned": topic["pinned"],
            "document_count": topic["document_count"],
            "question_count": counts.get(topic["topic_id"], 0),
        }
        for topic in learner_topics.list_pursued_topics(conn, user["id"], {}, "active")
    ]
    consent = docstore.get_user_settings(conn, user["id"])["ai_consent"]
    preparing = any(
        get_job_status(document_id)["status"] in ("running", "rate_limited")
        for document_id in docstore.list_filed_documents(conn, user["id"])
    )
    conn.close()
    return jsonify({
        "topics": topics,
        "ai_available": get_provider() is not None,
        "ai_consent": consent,
        "preparing": preparing,
    })


@app.route("/quiz/random", methods=["GET"])
@require_user
def get_random_quiz(user):
    count = min(max(request.args.get("count", default=10, type=int), 1), 50)
    conn = sqlite3.connect(DB_PATH)
    questions = quiz_bank.random_quiz(conn, user["id"], count, _topic_filter())
    conn.close()
    return jsonify(questions)


@app.route("/attempts", methods=["POST"])
@require_user
def add_attempt(user):
    data = request.json or {}
    question_id = data.get("question_id")
    selected_option_id = data.get("selected_option_id")
    time_spent_ms = data.get("time_spent_ms")
    if question_id is None or selected_option_id is None or time_spent_ms is None:
        return jsonify({"error": "question_id, selected_option_id, and time_spent_ms are required"}), 400

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not quiz_bank.can_answer(conn, user["id"], question_id):
        conn.close()
        return jsonify({"error": "Question not found"}), 404
    option = conn.execute(
        "SELECT id, is_correct, explanation FROM options WHERE id = ? AND question_id = ?",
        (selected_option_id, question_id),
    ).fetchone()
    if not option:
        conn.close()
        return jsonify({"error": "Option does not belong to question"}), 400

    correct_option = conn.execute(
        "SELECT explanation FROM options WHERE question_id = ? AND is_correct = 1 LIMIT 1",
        (question_id,),
    ).fetchone()
    is_correct = bool(option["is_correct"])
    conn.execute(
        """INSERT INTO attempts
        (user_id, question_id, selected_option_id, is_correct, time_spent_ms)
        VALUES (?, ?, ?, ?, ?)""",
        (user["id"], question_id, selected_option_id, is_correct, max(0, int(time_spent_ms))),
    )
    conn.commit()
    conn.close()
    return jsonify({"is_correct": is_correct, "explanation": correct_option["explanation"] if correct_option else None}), 201


@app.route("/stats", methods=["GET"])
@require_user
def get_stats(user):
    """This learner's results per question (question texts can come from private uploads)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute(
        """
    SELECT a.question_id as id, a.question_id, q.text as question_text,
           t.name as topic_name,
           SUM(CASE WHEN a.is_correct = 1 THEN 1 ELSE 0 END) as correct_attempts,
           SUM(CASE WHEN a.is_correct = 0 THEN 1 ELSE 0 END) as incorrect_attempts,
           MAX(a.created_at) as last_attempt_date
    FROM attempts a
    JOIN questions q ON a.question_id = q.id
    LEFT JOIN topics t ON q.topic_id = t.id
    WHERE a.user_id = ?
    GROUP BY a.question_id, q.text, t.name
    """,
        (user["id"],),
    )

    stats = [dict(row) for row in c.fetchall()]

    # Calculate success rate for each question
    for stat in stats:
        total_attempts = stat["correct_attempts"] + stat["incorrect_attempts"]
        if total_attempts > 0:
            stat["success_rate"] = (stat["correct_attempts"] / total_attempts) * 100
        else:
            stat["success_rate"] = 0

    conn.close()
    return jsonify(stats)


@app.route("/attempts/me", methods=["GET"])
@require_user
def get_my_attempts(user):
    conn = sqlite3.connect(DB_PATH)
    attempts = quiz_bank.list_attempts(conn, user["id"], _topic_filter())
    conn.close()
    return jsonify(attempts)


@app.route("/search", methods=["GET"])
@require_user
def search_questions(user):
    query = request.args.get("q", "")
    if not query:
        return jsonify({"error": "Search query is required"}), 400

    conn = sqlite3.connect(DB_PATH)
    questions = quiz_bank.list_questions(conn, user["id"], _topic_filter(), search=query)
    conn.close()
    return jsonify({"count": len(questions), "results": questions})


def _extraction_error_response(error: ExtractionError):
    return jsonify(error.to_dict()), error.http_status


@app.route("/api/documents/extract", methods=["POST"])
def extract_document_route():
    if "file" not in request.files or request.files["file"].filename == "":
        return _extraction_error_response(ExtractionError("no_file", "Please choose a file to upload."))

    upload = request.files["file"]
    data = upload.read()

    try:
        result = extract_document(data, upload.filename)
    except ExtractionError as error:
        return _extraction_error_response(error)
    except Exception:
        app.logger.exception("Unexpected error extracting document %r", upload.filename)
        return _extraction_error_response(
            ExtractionError(
                "internal_error",
                "Something went wrong while reading your file. Please try again.",
                500,
            )
        )

    return jsonify(result), 201


@app.route("/api/documents/chunk", methods=["POST"])
def chunk_document_route():
    try:
        if "file" in request.files and request.files["file"].filename:
            upload = request.files["file"]
            raw = upload.read()
            extracted = extract_document(raw, upload.filename)
            result = chunk_extracted(extracted)
        else:
            payload = request.get_json(silent=True) or {}
            text = payload.get("text", "")
            raw = text.encode("utf-8")
            result = chunk_pasted_text(text)
    except ExtractionError as error:
        return _extraction_error_response(error)
    except Exception:
        app.logger.exception("Unexpected error chunking document")
        return _extraction_error_response(
            ExtractionError(
                "internal_error",
                "Something went wrong while preparing your cards. Please try again.",
                500,
            )
        )

    # Computed from the raw bytes while they're briefly in memory, then discarded —
    # the file/text itself is never written anywhere (see documents_store.py).
    result["content_hash"] = docstore.compute_content_hash(raw)
    for topic in result["topics"]:
        topic["card_merges"] = merge_plan(topic)
    return jsonify(result), 201


def _document_error_response(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def _resolve_document_topic(conn, user_id, payload):
    """Validates an optional `topic_id` on a document payload. Filing an upload
    under a topic is an explicit choice, so that topic is also added to the
    learner's pursued list (left unchanged if it's already there).
    Returns (topic_id_or_None, error_response_or_None)."""
    if payload.get("topic_id") is None:
        return None, None
    topic_id = payload["topic_id"]
    if not isinstance(topic_id, int) or isinstance(topic_id, bool) or not learner_topics.topic_exists(conn, topic_id):
        return None, _document_error_response("invalid_topic", "That topic doesn't exist.", 400)
    learner_topics.pursue_topic(conn, user_id, topic_id)
    return topic_id, None


def _has_ai_consent(conn, user_id):
    return docstore.get_user_settings(conn, user_id)["ai_consent"] == "accepted"


def _payload_topics(payload):
    """The cards to store. Which ones are shown together ("card_merges") is worked out
    on every read, so it is not saved with them."""
    topics = payload.get("topics")
    if not isinstance(topics, list):
        return topics
    return [{k: v for k, v in t.items() if k != "card_merges"} if isinstance(t, dict) else t for t in topics]


def _refresh_saved_cards(conn, document_id, payload):
    """Same file uploaded again: its saved copy takes the newly chunked cards, keeping
    the progress of every card whose content is unchanged (see rechunk.py). If that
    fails the saved copy simply stays as it is."""
    topics = _payload_topics(payload)
    try:
        if not isinstance(topics, list) or not has_stable_ids(topics):
            return
        if docstore.load_raw_topics(conn, document_id) != topics:
            rechunk.replace_cards(conn, document_id, topics, payload.get("warnings") or [])
    except Exception:
        app.logger.exception("Could not refresh the cards of document %s", document_id)


@app.route("/api/documents", methods=["GET"])
@require_user
def list_my_documents(user):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    docs = docstore.list_documents(conn, user["id"])
    conn.close()
    return jsonify(docs)


@app.route("/api/documents", methods=["POST"])
@require_user
def save_document(user):
    payload = request.json or {}
    content_hash = payload.get("content_hash")
    if not content_hash:
        return _document_error_response("missing_content_hash", "Missing content hash.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    topic_id, topic_error = _resolve_document_topic(conn, user["id"], payload)
    if topic_error:
        conn.close()
        return topic_error

    existing_id = docstore.find_document_by_hash(conn, user["id"], content_hash)
    if existing_id:
        # The learner explicitly filed this upload under a topic: honour that on the
        # copy they already have, rather than silently dropping their choice.
        if "topic_id" in payload:
            learner_topics.set_document_topic(conn, user["id"], existing_id, topic_id)
        _refresh_saved_cards(conn, existing_id, payload)
        detail = docstore.get_document_detail(conn, user["id"], existing_id)
        conn.close()
        return jsonify({"duplicate": True, "document": detail}), 200

    title = (payload.get("title") or "Untitled document").strip() or "Untitled document"
    source_type = payload.get("source_type") or "txt"
    layout = payload.get("layout") or "document"
    topics = _payload_topics(payload) or []
    warnings = payload.get("warnings") or []

    document_id = docstore.create_document(
        conn, user["id"], title, source_type, layout, content_hash, topics, warnings, topic_id=topic_id
    )
    detail = docstore.get_document_detail(conn, user["id"], document_id)
    conn.close()
    return jsonify({"duplicate": False, "document": detail}), 201


@app.route("/api/documents/<int:document_id>", methods=["GET"])
@require_user
def get_my_document(user, document_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    detail = docstore.get_document_detail(conn, user["id"], document_id)
    conn.close()
    if not detail:
        return _document_error_response("not_found", "Document not found.", 404)
    return jsonify(detail)


@app.route("/api/documents/<int:document_id>", methods=["PATCH"])
@require_user
def rename_my_document(user, document_id):
    """Rename a document and/or file it under a topic (`topic_id`, or `null` to unfile)."""
    payload = request.json or {}
    if "title" not in payload and "topic_id" not in payload:
        return _document_error_response("nothing_to_update", "Send a title or a topic_id.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)

    if "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            conn.close()
            return _document_error_response("invalid_title", "Title cannot be empty.", 400)
        docstore.rename_document(conn, user["id"], document_id, title)

    prepare_questions = False
    if "topic_id" in payload:
        topic_id, topic_error = _resolve_document_topic(conn, user["id"], payload)
        if topic_error:
            conn.close()
            return topic_error
        learner_topics.set_document_topic(conn, user["id"], document_id, topic_id)
        prepare_questions = topic_id is not None and _has_ai_consent(conn, user["id"])

    conn.close()
    if prepare_questions:
        start_enhancement_job(document_id, DB_PATH)
    return jsonify({"ok": True})


@app.route("/api/documents/<int:document_id>", methods=["DELETE"])
@require_user
def delete_my_document(user, document_id):
    conn = sqlite3.connect(DB_PATH)
    ok = docstore.delete_document(conn, user["id"], document_id)
    conn.close()
    if not ok:
        return _document_error_response("not_found", "Document not found.", 404)
    return jsonify({"ok": True})


@app.route("/api/documents/<int:document_id>/reset", methods=["POST"])
@require_user
def reset_my_document(user, document_id):
    # Optional body {"topics": [...], "warnings": [...]}: "start fresh" on a re-upload
    # sends the newly chunked cards so the saved document is rebuilt from them.
    payload = request.get_json(silent=True) or {}
    topics = _payload_topics(payload)
    if topics is not None and (not isinstance(topics, list) or not topics):
        return _document_error_response("invalid_topics", "Topics must be a non-empty list.", 400)
    warnings = payload.get("warnings") if isinstance(payload.get("warnings"), list) else []

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    ok = docstore.reset_progress(conn, user["id"], document_id, topics=topics, warnings=warnings)
    conn.close()
    if not ok:
        return _document_error_response("not_found", "Document not found.", 404)
    return jsonify({"ok": True})


@app.route("/api/documents/<int:document_id>/progress", methods=["PATCH"])
@require_user
def update_my_card_progress(user, document_id):
    payload = request.json or {}
    group_id = payload.get("group_id")
    if not group_id:
        return _document_error_response("missing_group_id", "group_id is required.", 400)

    status = payload.get("status")
    if status not in (None, "got_it", "confused"):
        return _document_error_response("invalid_status", "status must be got_it, confused, or null.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)

    result = docstore.update_progress(
        conn,
        user["id"],
        document_id,
        group_id,
        status=status,
        saved=payload.get("saved"),
        status_provided="status" in payload,
        saved_provided="saved" in payload,
    )
    conn.close()
    return jsonify(result)


@app.route("/api/documents/<int:document_id>/quiz-answers", methods=["PATCH"])
@require_user
def save_my_quiz_answer(user, document_id):
    payload = request.json or {}
    topic_id = payload.get("topic_id")
    question_index = payload.get("question_index")
    selected_index = payload.get("selected_index")

    if not isinstance(topic_id, str) or not topic_id:
        return _document_error_response("missing_topic_id", "topic_id is required.", 400)
    if not isinstance(question_index, int) or isinstance(question_index, bool) or question_index < 0:
        return _document_error_response("invalid_question_index", "question_index must be a non-negative integer.", 400)
    if not isinstance(selected_index, int) or isinstance(selected_index, bool) or selected_index < 0:
        return _document_error_response("invalid_selected_index", "selected_index must be a non-negative integer.", 400)
    # Where the answer was given: the quick check after a topic, a Review session, or
    # the Final check at the end of the material. Stored with the answer history.
    context = payload.get("context", "topic")
    if context not in docstore.QUICK_CHECK_CONTEXTS:
        return _document_error_response("invalid_context", "context must be topic, review or final.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)

    result = docstore.save_quiz_answer(
        conn, user["id"], document_id, topic_id, question_index, selected_index, context
    )
    conn.close()
    if result is None:
        return _document_error_response("invalid_question", "That quiz question doesn't exist.", 400)
    return jsonify(result)


@app.route("/api/documents/<int:document_id>/quick-checks/flag", methods=["POST"])
@require_user
def flag_my_quick_check(user, document_id):
    """Learner reports a quick-check question as wrong or confusing. It's hidden right
    away, its answers stop counting, and (if AI is on for them) a replacement is
    written in the background."""
    payload = request.json or {}
    topic_id = payload.get("topic_id")
    question_index = payload.get("question_index")
    reason = payload.get("reason")
    if not isinstance(topic_id, str) or not topic_id:
        return _document_error_response("missing_topic_id", "topic_id is required.", 400)
    if not isinstance(question_index, int) or isinstance(question_index, bool) or question_index < 0:
        return _document_error_response("invalid_question_index", "question_index must be a non-negative integer.", 400)
    if reason is not None and (not isinstance(reason, str) or len(reason) > 500):
        return _document_error_response("invalid_reason", "reason must be text of at most 500 characters.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)
    hidden = docstore.flag_quick_check_question(
        conn, user["id"], document_id, topic_id, question_index, (reason or "").strip() or None
    )
    consent = docstore.get_user_settings(conn, user["id"])["ai_consent"]
    conn.close()
    if hidden is None:
        return _document_error_response("invalid_question", "That quiz question doesn't exist.", 400)

    replacing = consent == "accepted" and regenerate_quick_check(DB_PATH, document_id, topic_id)
    return jsonify({"ok": True, "replacement_requested": bool(replacing)})


def _parse_position_anchor(raw):
    """None if absent (older clients send only last_card_index), False if
    malformed, otherwise the normalized anchor that's safe to store."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return False
    kind = raw.get("kind")
    if kind == "card":
        group_id, part_number = raw.get("group_id"), raw.get("part_number")
        if not isinstance(group_id, str) or not group_id or len(group_id) > 200:
            return False
        if not isinstance(part_number, int) or isinstance(part_number, bool) or part_number < 1:
            return False
        return {"kind": "card", "group_id": group_id, "part_number": part_number}
    if kind in ("topic_intro", "quiz_check"):
        topic_id = raw.get("topic_id")
        if not isinstance(topic_id, str) or not topic_id or len(topic_id) > 200:
            return False
        return {"kind": kind, "topic_id": topic_id}
    return False


@app.route("/api/documents/<int:document_id>/position", methods=["PATCH"])
@require_user
def update_my_document_position(user, document_id):
    payload = request.json or {}
    last_card_index = payload.get("last_card_index")
    if not isinstance(last_card_index, int) or isinstance(last_card_index, bool) or last_card_index < 0:
        return _document_error_response("invalid_position", "last_card_index must be a non-negative integer.", 400)

    anchor = _parse_position_anchor(payload.get("position"))
    if anchor is False:
        return _document_error_response("invalid_position", "position is not a valid card/topic reference.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)

    docstore.update_position(conn, user["id"], document_id, last_card_index, anchor)
    conn.close()
    return jsonify({"ok": True})


# --- LLM layer (step 5): availability, consent, enhancement, explain-simpler ---


@app.route("/api/ai/status", methods=["GET"])
def ai_status():
    # Public — the frontend needs this before a student has even logged in, to
    # decide whether to ever mention AI features at all.
    return jsonify({"available": get_provider() is not None})


@app.route("/api/me/settings", methods=["GET"])
@require_user
def get_my_settings(user):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    settings = docstore.get_user_settings(conn, user["id"])
    conn.close()
    return jsonify(settings)


@app.route("/api/me/settings", methods=["PATCH"])
@require_user
def update_my_settings(user):
    payload = request.json or {}
    ai_consent = payload.get("ai_consent")
    if ai_consent not in ("accepted", "declined"):
        return _document_error_response("invalid_ai_consent", "ai_consent must be 'accepted' or 'declined'.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    newly_accepted = ai_consent == "accepted" and not _has_ai_consent(conn, user["id"])
    settings = docstore.set_user_settings(conn, user["id"], ai_consent)
    filed = docstore.list_filed_documents(conn, user["id"]) if newly_accepted else []
    conn.close()
    # "Turning on AI adds questions": also to material filed while it was off.
    start_enhancement_jobs(filed, DB_PATH)
    return jsonify(settings)


@app.route("/api/documents/<int:document_id>/enhance", methods=["POST"])
@require_user
def enhance_my_document(user, document_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)
    settings = docstore.get_user_settings(conn, user["id"])
    conn.close()

    # "If they choose original text only, nothing is sent to the AI" — enforced
    # here, server-side, not just by the frontend not asking.
    if settings["ai_consent"] != "accepted":
        return _document_error_response(
            "ai_consent_required", "AI simplification requires your consent first.", 403
        )

    status = start_enhancement_job(document_id, DB_PATH)
    return jsonify({"status": status})


@app.route("/api/documents/<int:document_id>/enhancement-status", methods=["GET"])
@require_user
def get_my_enhancement_status(user, document_id):
    conn = sqlite3.connect(DB_PATH)
    owned = docstore.is_document_owner(conn, user["id"], document_id)
    conn.close()
    if not owned:
        return _document_error_response("not_found", "Document not found.", 404)

    return jsonify(get_job_status(document_id))


@app.route("/api/documents/<int:document_id>/cards/<group_id>/explain-simpler", methods=["POST"])
@require_user
def explain_card_simpler(user, document_id, group_id):
    payload = request.json or {}
    level = payload.get("level", 1)
    if level not in (1, 2):
        return _document_error_response("invalid_level", "level must be 1 or 2.", 400)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not docstore.is_document_owner(conn, user["id"], document_id):
        conn.close()
        return _document_error_response("not_found", "Document not found.", 404)
    settings = docstore.get_user_settings(conn, user["id"])
    conn.close()

    if settings["ai_consent"] != "accepted":
        return _consent_required_response(settings["ai_consent"])

    result, error_code = request_explain_simpler(DB_PATH, document_id, group_id, level)
    if error_code:
        return _explain_error_response(error_code)

    return jsonify(result)


def _consent_required_response(current_consent):
    # `ai_consent` tells the frontend which friendly prompt to show instead of an
    # error: never asked (null) vs. previously chose original text only ("declined").
    return jsonify({
        "error": {"code": "ai_consent_required", "message": "AI simplification requires your consent first."},
        "ai_consent": current_consent,
    }), 403


def _explain_error_response(error_code: str):
    messages = {
        "ai_disabled": "AI simplification isn't available right now.",
        "not_found": "That card couldn't be found.",
        "ai_unavailable": "The AI couldn't explain this right now. Please try again in a moment.",
    }
    status_codes = {"ai_disabled": 503, "not_found": 404, "ai_unavailable": 503}
    return _document_error_response(error_code, messages[error_code], status_codes[error_code])


# Explaining a card that isn't saved on the server — a logged-out student, or a
# logged-in one whose document save failed. Anyone can call it, so the card text
# is capped and calls are rate-limited per IP to protect the free-tier AI quota.
EXPLAIN_TEXT_MAX_CHARS = 6000
EXPLAIN_TITLE_MAX_CHARS = 300
ANONYMOUS_EXPLAIN_LIMIT = 20
ANONYMOUS_EXPLAIN_WINDOW_SECONDS = 10 * 60
_anonymous_explain_calls = {}  # ip -> [timestamps]
_anonymous_explain_lock = threading.Lock()


def _anonymous_explain_allowed(ip: str) -> bool:
    now = time.time()
    with _anonymous_explain_lock:
        recent = [t for t in _anonymous_explain_calls.get(ip, []) if now - t < ANONYMOUS_EXPLAIN_WINDOW_SECONDS]
        if len(recent) >= ANONYMOUS_EXPLAIN_LIMIT:
            _anonymous_explain_calls[ip] = recent
            return False
        recent.append(now)
        _anonymous_explain_calls[ip] = recent
        return True


@app.route("/api/ai/explain-simpler", methods=["POST"])
def explain_text_simpler():
    payload = request.json or {}
    level = payload.get("level", 1)
    title = payload.get("title")
    text = payload.get("text")
    previous = payload.get("previous_explanation")
    if level not in (1, 2):
        return _document_error_response("invalid_level", "level must be 1 or 2.", 400)
    if not isinstance(title, str) or not isinstance(text, str) or not text.strip():
        return _document_error_response("invalid_card", "title and text are required.", 400)
    if len(text) > EXPLAIN_TEXT_MAX_CHARS or len(title) > EXPLAIN_TITLE_MAX_CHARS:
        return _document_error_response("card_too_long", "That card is too long to explain in one go.", 400)
    if previous is not None and (not isinstance(previous, str) or len(previous) > EXPLAIN_TEXT_MAX_CHARS):
        return _document_error_response("invalid_previous", "previous_explanation must be a short string.", 400)

    user = get_token_user()
    if user:
        # Logged in: the saved account choice is what counts, same as everywhere else.
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        settings = docstore.get_user_settings(conn, user["id"])
        conn.close()
        if settings["ai_consent"] != "accepted":
            return _consent_required_response(settings["ai_consent"])
    else:
        # Logged out: there's no account to store a choice on, so the student's
        # choice for this browser session travels with the request. Nothing is sent
        # to the AI unless they explicitly said yes in this session.
        if payload.get("session_consent") != "accepted":
            return _consent_required_response(None)
        if not _anonymous_explain_allowed(request.remote_addr or "unknown"):
            return _document_error_response(
                "rate_limited", "Lots of explanations requested just now. Please try again in a few minutes.", 429
            )

    result, error_code = explain_simpler_for_text(title, text, level, previous)
    if error_code:
        return _explain_error_response(error_code)
    return jsonify(result)


@app.errorhandler(413)
def handle_file_too_large(_error):
    return _extraction_error_response(
        ExtractionError("file_too_large", "That file is larger than 25 MB. Please upload a smaller file.", 413)
    )


# Create folder for image uploads if it doesn't exist
if not os.path.exists("uploads"):
    os.makedirs("uploads")

if __name__ == "__main__":
    app.run(debug=True)
