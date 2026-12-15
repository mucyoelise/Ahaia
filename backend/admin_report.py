"""The admin report: who is learning what, how it is going, and a dated activity log.

Most of the log is read from dates the app already stores, so it also covers what
happened before this module existed. Only sign-ins and report downloads had no record
of their own; those go into `activity_log`. Anything a learner deletes leaves the log too.

Dates are stored in UTC. `offset_minutes` (minutes ahead of UTC) says which local time
the admin reads the report in, and where their days begin and end.
"""

import sqlite3
from datetime import datetime, timedelta, timezone

import documents_store

DB_TIME = "%Y-%m-%d %H:%M:%S"
MAX_OFFSET_MINUTES = 14 * 60

ACTION_LABELS = {
    "joined": "Created an account",
    "signed_in": "Signed in",
    "topic_added": "Started a topic",
    "uploaded": "Added material",
    "quiz_right": "Quiz answer: correct",
    "quiz_wrong": "Quiz answer: wrong",
    "check_right": "Quick check: correct",
    "check_wrong": "Quick check: wrong",
    "card_got_it": "Understood a card",
    "card_confused": "Confused by a card",
    "card_saved": "Saved a card",
    "flagged": "Reported a question",
    "report": "Downloaded the admin report",
}

# Every dated thing in the database, as (at, user_id, action, detail).
_EVENTS = """
    SELECT created_at AS at, id AS user_id, 'joined' AS action, '' AS detail FROM users
    UNION ALL SELECT created_at, user_id, action, '' FROM activity_log
    UNION ALL SELECT ut.added_at, ut.user_id, 'topic_added', t.name
        FROM user_topics ut JOIN topics t ON t.id = ut.topic_id
    UNION ALL SELECT created_at, user_id, 'uploaded', title FROM documents
    UNION ALL SELECT a.created_at, a.user_id, CASE WHEN a.is_correct THEN 'quiz_right' ELSE 'quiz_wrong' END,
            COALESCE(q.text, a.kept_question_text, '')
        FROM attempts a LEFT JOIN questions q ON q.id = a.question_id
    UNION ALL SELECT qa.created_at, qa.user_id, CASE WHEN qa.is_correct THEN 'check_right' ELSE 'check_wrong' END,
            COALESCE(d.title, '')
        FROM quick_check_attempts qa LEFT JOIN documents d ON d.id = qa.document_id
    UNION ALL SELECT p.updated_at, p.user_id,
            CASE p.status WHEN 'got_it' THEN 'card_got_it' WHEN 'confused' THEN 'card_confused' ELSE 'card_saved' END,
            COALESCE(d.title, '')
        FROM card_progress p LEFT JOIN documents d ON d.id = p.document_id
        WHERE p.status IS NOT NULL OR p.saved
    UNION ALL SELECT created_at, user_id, 'flagged', question_text FROM quick_check_flags
"""


class ReportError(ValueError):
    """The message is safe to show to the admin."""


def init_activity_log(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )
    conn.commit()


def record(conn: sqlite3.Connection, user_id: int, action: str) -> None:
    conn.execute("INSERT INTO activity_log (user_id, action) VALUES (?, ?)", (user_id, action))
    conn.commit()


def is_admin(conn: sqlite3.Connection, user_id: int) -> bool:
    row = conn.execute("SELECT is_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row and row[0])


def set_admin(conn: sqlite3.Connection, email: str, allowed: bool) -> bool:
    """Returns False when there is no such account."""
    changed = conn.execute(
        "UPDATE users SET is_admin = ? WHERE email = ?", (allowed, email.strip().lower())
    ).rowcount
    conn.commit()
    return changed > 0


def parse_options(args) -> dict:
    """`from` and `to` (local days, both included, both optional) and `offset`."""
    try:
        offset = int(args.get("offset") or 0)
        start, end = (
            datetime.strptime(args[name], "%Y-%m-%d").date() if args.get(name) else None for name in ("from", "to")
        )
    except ValueError as error:
        raise ReportError("Dates must look like 2026-01-31.") from error
    if abs(offset) > MAX_OFFSET_MINUTES:
        raise ReportError("That time zone isn't valid.")
    if start and end and start > end:
        raise ReportError("The start date must be before the end date.")
    return {"start": start, "end": end, "offset_minutes": offset}


def build_report(conn: sqlite3.Connection, mastery_for, start=None, end=None, offset_minutes=0, log_limit=200) -> dict:
    """`mastery_for(user_id)` gives a learner's mastery per topic (app.compute_mastery).

    The dates narrow the activity log and its counts. Learners and topics are always
    shown as they stand now, because past mastery isn't stored.
    """
    conn.row_factory = sqlite3.Row
    shift = timedelta(minutes=offset_minutes)

    def local(value):
        return (datetime.strptime(value[:19].replace("T", " "), DB_TIME) + shift).strftime("%Y-%m-%d %H:%M") if value else None

    where, params = _period(start, end, shift)
    last_active = dict(conn.execute(f"SELECT user_id, MAX(at) FROM ({_EVENTS}) GROUP BY user_id").fetchall())

    learners = []
    for user in conn.execute(
        "SELECT id, email, first_name, last_name, created_at, is_admin FROM users ORDER BY created_at, id"
    ).fetchall():
        learners.append(_learner(conn, user, mastery_for(user["id"]), last_active.get(user["id"]), local))
    names = {learner["id"]: learner["name"] for learner in learners}

    counts = dict(conn.execute(f"SELECT action, COUNT(*) FROM ({_EVENTS}) {where} GROUP BY action", params).fetchall())
    active = conn.execute(f"SELECT COUNT(DISTINCT user_id) FROM ({_EVENTS}) {where}", params).fetchone()[0]
    log = conn.execute(f"SELECT * FROM ({_EVENTS}) {where} ORDER BY at DESC LIMIT ?", (*params, log_limit)).fetchall()
    correct = counts.get("quiz_right", 0) + counts.get("check_right", 0)

    return {
        "generated_at": (datetime.now(timezone.utc) + shift).strftime("%Y-%m-%d %H:%M"),
        "from": start.isoformat() if start else None,
        "to": end.isoformat() if end else None,
        "period": {
            "active_users": active,
            "new_accounts": counts.get("joined", 0),
            "sign_ins": counts.get("signed_in", 0),
            "materials_added": counts.get("uploaded", 0),
            "answers": correct + counts.get("quiz_wrong", 0) + counts.get("check_wrong", 0),
            "correct_answers": correct,
        },
        "topics": _topic_overview(learners),
        "learners": learners,
        "activity": [
            {
                "at": local(row["at"]),
                "user": names.get(row["user_id"], "Deleted account"),
                "action": ACTION_LABELS.get(row["action"], row["action"]),
                "detail": " ".join((row["detail"] or "").split()),
            }
            for row in log
        ],
        "activity_total": sum(counts.values()),
    }


def _period(start, end, shift):
    clauses, params = [], []
    midnight = datetime.min.time()
    if start:
        clauses.append("at >= ?")
        params.append((datetime.combine(start, midnight) - shift).strftime(DB_TIME))
    if end:
        clauses.append("at < ?")
        params.append((datetime.combine(end, midnight) + timedelta(days=1) - shift).strftime(DB_TIME))
    return ("WHERE " + " AND ".join(clauses) if clauses else ""), params


def _learner(conn, user, mastery, last_active, local) -> dict:
    chosen = {
        row["topic_id"]: row
        for row in conn.execute("SELECT * FROM user_topics WHERE user_id = ?", (user["id"],)).fetchall()
    }
    topics = []
    for topic in mastery:
        choice = chosen.get(topic["topic_id"])
        if not choice and not topic["attempt_count"]:
            continue  # in the shared catalogue, but nothing to do with this learner
        topics.append(
            {
                "topic_id": topic["topic_id"],
                "name": topic["name"],
                "state": choice["state"] if choice else None,  # None: answered questions without adding the topic
                "started_at": local(choice["added_at"]) if choice else None,
                "target_date": choice["target_date"] if choice else None,
                "goal_mastery": choice["goal_mastery"] if choice else None,
                "mastery": topic["mastery"],
                "status": topic["status"],
                "answers": topic["attempt_count"],
                "correct_answers": topic["correct_count"],
                "last_answer_at": local(topic["last_attempt_at"]),
            }
        )
    materials = [
        {
            "title": doc["title"],
            "type": doc["source_type"],
            "topic_id": doc["topic_id"],
            "topic": doc["topic_name"],
            "cards": doc["card_count"],
            "understood": doc["understood_count"],
            "confused": doc["confused_count"],
            "added_at": local(doc["created_at"]),
            "last_studied_at": local(doc["last_studied_at"]),
        }
        for doc in documents_store.list_documents(conn, user["id"])
    ]
    answers, correct = conn.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM (
            SELECT is_correct FROM attempts WHERE user_id = ?
            UNION ALL SELECT is_correct FROM quick_check_attempts WHERE user_id = ?)
        """,
        (user["id"], user["id"]),
    ).fetchone()
    return {
        "id": user["id"],
        "name": " ".join(filter(None, (user["first_name"], user["last_name"]))) or user["email"],
        "email": user["email"],
        "is_admin": bool(user["is_admin"]),
        "joined_at": local(user["created_at"]),
        "last_active_at": local(last_active),
        "answers": answers,
        "correct_answers": correct,
        "topics": topics,
        "materials": materials,
    }


def _topic_overview(learners: list) -> list:
    overview = {}

    def entry(topic_id, name):
        return overview.setdefault(
            topic_id,
            {"topic_id": topic_id, "name": name, "learners": 0, "materials": 0, "answers": 0, "correct_answers": 0, "scores": []},
        )

    for learner in learners:
        for topic in learner["topics"]:
            row = entry(topic["topic_id"], topic["name"])
            row["learners"] += 1
            row["answers"] += topic["answers"]
            row["correct_answers"] += topic["correct_answers"]
            if topic["mastery"] is not None:
                row["scores"].append(topic["mastery"])
        for material in learner["materials"]:
            if material["topic_id"] is not None:
                entry(material["topic_id"], material["topic"])["materials"] += 1
    for row in overview.values():
        scores = row.pop("scores")
        row["average_mastery"] = sum(scores) / len(scores) if scores else None
    return sorted(overview.values(), key=lambda row: (-row["learners"], row["name"].lower()))
