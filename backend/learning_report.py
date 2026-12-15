"""The learner's weekly report: one summary of the last 7 days, built only from data
the app already records.

Days are counted in the learner's own time zone. The browser sends its offset the
way JavaScript reports it (`Date.getTimezoneOffset()`: minutes to add to local time
to get UTC, so UTC+2 is -120). Every timestamp in the database is UTC.

Honest limits, kept out of the numbers on purpose:
- Time spent reading cards isn't recorded, so the report has no "study time".
- card_progress and document_position keep only their latest change. A card marked
  on Monday and re-marked on Thursday counts as Thursday's activity only, so
  activity from those two tables can only undercount past days, never invent them.
"""

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

import documents_store as docstore
import learner_topics

REPORT_DAYS = 7
MAX_TZ_OFFSET_MINUTES = 14 * 60
REVIEW_LIST_LIMIT = 10
REPEATED_MISS_COUNT = 2
SQL_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_tz_offset(raw) -> int:
    """Minutes, JavaScript convention. Anything missing or invalid means UTC."""
    try:
        offset = int(raw)
    except (TypeError, ValueError):
        return 0
    if abs(offset) > MAX_TZ_OFFSET_MINUTES:
        return 0
    return offset


def _local_date(utc_text: str, tz_offset: int) -> date:
    return (datetime.strptime(utc_text[:19], SQL_TIME_FORMAT) - timedelta(minutes=tz_offset)).date()


def _utc_start_of(local_day: date, tz_offset: int) -> str:
    """The UTC moment the learner's local day begins, as stored in the database."""
    local_midnight = datetime(local_day.year, local_day.month, local_day.day)
    return (local_midnight + timedelta(minutes=tz_offset)).strftime(SQL_TIME_FORMAT)


def _activity_events(conn: sqlite3.Connection, user_id: int):
    """(kind, utc timestamp) for everything the learner did that the app records."""
    queries = {
        "quiz_answers": "SELECT created_at FROM attempts WHERE user_id = ?",
        "quick_check_answers": "SELECT created_at FROM quick_check_attempts WHERE user_id = ?",
        "cards_marked": (
            "SELECT updated_at FROM card_progress "
            "WHERE user_id = ? AND (status IS NOT NULL OR saved = 1)"
        ),
        "materials_opened": "SELECT updated_at FROM document_position WHERE user_id = ?",
    }
    for kind, query in queries.items():
        for (timestamp,) in conn.execute(query, (user_id,)).fetchall():
            if timestamp:
                yield kind, timestamp


def _streaks(active_days: set, today: date) -> dict:
    """Current streak: consecutive active days ending today. It stays alive through
    today until the day is over, so a learner who studied yesterday but not yet
    today still sees their streak instead of a zero."""
    current = 0
    day = today if today in active_days else today - timedelta(days=1)
    while day in active_days:
        current += 1
        day -= timedelta(days=1)

    longest = 0
    run = 0
    previous = None
    for day in sorted(active_days):
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return {"current_streak": current, "longest_streak": longest}


def build_activity(conn: sqlite3.Connection, user_id: int, today: date, tz_offset: int) -> dict:
    kinds = ("quiz_answers", "quick_check_answers", "cards_marked", "materials_opened")
    first_day = today - timedelta(days=REPORT_DAYS - 1)
    days = {
        first_day + timedelta(days=i): {kind: 0 for kind in kinds}
        for i in range(REPORT_DAYS)
    }
    all_active_days = set()
    for kind, timestamp in _activity_events(conn, user_id):
        local_day = _local_date(timestamp, tz_offset)
        if local_day > today:
            continue
        all_active_days.add(local_day)
        if local_day in days:
            days[local_day][kind] += 1

    day_list = [
        {"date": day.isoformat(), "active": any(counts.values()), **counts}
        for day, counts in sorted(days.items())
    ]
    return {
        "days": day_list,
        "active_days": sum(1 for day in day_list if day["active"]),
        **_streaks(all_active_days, today),
    }


def _accuracy(conn: sqlite3.Connection, user_id: int, start: str, end: str) -> dict:
    quiz = conn.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM attempts
        WHERE user_id = ? AND created_at >= ? AND created_at < ?
        """,
        (user_id, start, end),
    ).fetchone()
    by_context = {context: {"answered": 0, "correct": 0} for context in ("topic", "review", "final")}
    for context, answered, correct in conn.execute(
        """
        SELECT context, COUNT(*), COALESCE(SUM(is_correct), 0) FROM quick_check_attempts
        WHERE user_id = ? AND created_at >= ? AND created_at < ?
        GROUP BY context
        """,
        (user_id, start, end),
    ).fetchall():
        by_context[context] = {"answered": answered, "correct": correct}
    return {
        "quiz": {"answered": quiz[0], "correct": quiz[1]},
        "quick_checks": {
            "answered": sum(c["answered"] for c in by_context.values()),
            "correct": sum(c["correct"] for c in by_context.values()),
            "by_context": by_context,
        },
    }


def build_topics(conn: sqlite3.Connection, user_id: int, mastery_now: list, mastery_before: list) -> list:
    """The learner's own pursued topics, with this week's movement and their goal."""
    now_by_topic = {row["topic_id"]: row for row in mastery_now}
    before_by_topic = {row["topic_id"]: row for row in mastery_before}
    topics = learner_topics.list_pursued_topics(conn, user_id, now_by_topic)
    result = []
    for topic in topics:
        before = before_by_topic.get(topic["topic_id"], {})
        goal = topic["goal_mastery"]
        result.append(
            {
                "topic_id": topic["topic_id"],
                "name": topic["name"],
                "state": topic["state"],
                "mastery": topic["mastery"],
                "status": topic["status"],
                "mastery_week_ago": before.get("mastery"),
                "status_week_ago": before.get("status", "not_started"),
                "answers_this_week": topic["attempt_count"] - before.get("attempt_count", 0),
                "goal_mastery": goal,
                "goal_reached": goal is not None and topic["mastery"] is not None and topic["mastery"] >= goal,
                "target_date": topic["target_date"],
            }
        )
    return result


def _card_titles(conn: sqlite3.Connection, user_id: int, document_id: int) -> dict:
    """group_id -> {title, status, saved}, as the learner sees the cards (merged
    continuation cards count once, with their progress combined)."""
    detail = docstore.get_document_detail(conn, user_id, document_id)
    if not detail:
        return {}
    cards = {}
    for topic in detail["topics"]:
        for card in topic["cards"]:
            group_id = card.get("group_id")
            if group_id and group_id not in cards:
                cards[group_id] = {
                    "title": card.get("title") or topic.get("title") or "Untitled card",
                    "topic_title": topic.get("title"),
                    "status": card.get("status"),
                    "saved": card.get("saved"),
                }
    return cards


def _review_cards(conn: sqlite3.Connection, user_id: int, documents: list) -> dict:
    confused, saved = [], []
    for document in documents:
        if not (document["confused_count"] or document["saved_count"]):
            continue
        for group_id, card in _card_titles(conn, user_id, document["id"]).items():
            entry = {
                "document_id": document["id"],
                "document_title": document["title"],
                "group_id": group_id,
                "title": card["title"],
                "topic_title": card["topic_title"],
            }
            if card["status"] == "confused":
                confused.append(entry)
            if card["saved"]:
                saved.append(entry)
    return {
        "confused_cards": confused[:REVIEW_LIST_LIMIT],
        "confused_total": len(confused),
        "saved_cards": saved[:REVIEW_LIST_LIMIT],
        "saved_total": len(saved),
    }


def _repeated_quiz_misses(conn: sqlite3.Connection, user_id: int) -> list:
    """Quizzes-page questions missed at least twice and still wrong the last time."""
    rows = conn.execute(
        """
        SELECT COALESCE(q.text, a.kept_question_text) AS text,
               COALESCE(t.name, a.kept_topic_name) AS topic_name,
               a.is_correct, a.created_at, a.question_id
        FROM attempts a
        LEFT JOIN questions q ON q.id = a.question_id
        LEFT JOIN topics t ON t.id = COALESCE(q.topic_id, a.kept_topic_id)
        WHERE a.user_id = ?
        ORDER BY a.created_at DESC, a.id DESC
        """,
        (user_id,),
    ).fetchall()
    by_question = {}
    for row in rows:
        key = ("quiz", row["question_id"])
        entry = by_question.setdefault(
            key,
            {
                "source": "quiz",
                "question": row["text"],
                "topic_name": row["topic_name"],
                "misses": 0,
                "last_correct": bool(row["is_correct"]),
                "last_answered_at": row["created_at"],
            },
        )
        if not row["is_correct"]:
            entry["misses"] += 1
    return list(by_question.values())


def _repeated_quick_check_misses(conn: sqlite3.Connection, user_id: int) -> list:
    rows = conn.execute(
        """
        SELECT qa.document_id, qa.topic_id, qa.question_index, qa.is_correct, qa.created_at,
               d.title AS document_title
        FROM quick_check_attempts qa
        JOIN documents d ON d.id = qa.document_id AND d.user_id = qa.user_id
        WHERE qa.user_id = ?
        ORDER BY qa.created_at DESC, qa.id DESC
        """,
        (user_id,),
    ).fetchall()
    question_text = {}
    by_question = {}
    for row in rows:
        document_id = row["document_id"]
        if document_id not in question_text:
            stored = conn.execute(
                "SELECT quick_checks_json FROM document_cards WHERE document_id = ?", (document_id,)
            ).fetchone()
            question_text[document_id] = json.loads(stored[0]) if stored else {}
        questions = question_text[document_id].get(row["topic_id"]) or []
        index = row["question_index"]
        if index >= len(questions) or questions[index].get("hidden"):
            continue  # reported and replaced, so not worth reviewing any more
        key = ("quick_check", document_id, row["topic_id"], index)
        entry = by_question.setdefault(
            key,
            {
                "source": "quick_check",
                "question": questions[index].get("question"),
                "topic_name": row["document_title"],
                "document_id": document_id,
                "misses": 0,
                "last_correct": bool(row["is_correct"]),
                "last_answered_at": row["created_at"],
            },
        )
        if not row["is_correct"]:
            entry["misses"] += 1
    return list(by_question.values())


def repeated_misses(conn: sqlite3.Connection, user_id: int) -> list:
    entries = _repeated_quiz_misses(conn, user_id) + _repeated_quick_check_misses(conn, user_id)
    struggling = [
        entry for entry in entries
        if entry["question"] and entry["misses"] >= REPEATED_MISS_COUNT and not entry["last_correct"]
    ]
    # Most misses first; among equals, the most recently missed first.
    struggling.sort(key=lambda entry: (entry["misses"], entry["last_answered_at"]), reverse=True)
    for entry in struggling:
        del entry["last_correct"]
    return struggling[:REVIEW_LIST_LIMIT]


def build_materials(documents: list, week_start: str) -> list:
    return [
        {
            "document_id": document["id"],
            "title": document["title"],
            "topic_name": document["topic_name"],
            "card_count": document["card_count"],
            "understood_count": document["understood_count"],
            "confused_count": document["confused_count"],
            "saved_count": document["saved_count"],
            "last_studied_at": document["last_studied_at"],
            "studied_this_week": bool(document["last_studied_at"]) and document["last_studied_at"] >= week_start,
        }
        for document in documents
    ]


def build_report(conn: sqlite3.Connection, user_id: int, compute_mastery, tz_offset: int = 0, now=None) -> dict:
    """`compute_mastery(user_id, as_of=None)` is passed in by app.py, which owns it."""
    conn.row_factory = sqlite3.Row
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    today = (now - timedelta(minutes=tz_offset)).date()
    week_first_day = today - timedelta(days=REPORT_DAYS - 1)
    week_start = _utc_start_of(week_first_day, tz_offset)
    previous_week_start = _utc_start_of(week_first_day - timedelta(days=REPORT_DAYS), tz_offset)
    tomorrow_start = _utc_start_of(today + timedelta(days=1), tz_offset)

    documents = docstore.list_documents(conn, user_id)
    return {
        "period": {
            "start_date": week_first_day.isoformat(),
            "end_date": today.isoformat(),
            "days": REPORT_DAYS,
            "generated_at": now.strftime(SQL_TIME_FORMAT),
            "tz_offset": tz_offset,
        },
        "activity": build_activity(conn, user_id, today, tz_offset),
        "accuracy": {
            "this_week": _accuracy(conn, user_id, week_start, tomorrow_start),
            "previous_week": _accuracy(conn, user_id, previous_week_start, week_start),
        },
        "topics": build_topics(conn, user_id, compute_mastery(user_id), compute_mastery(user_id, as_of=week_start)),
        "review": {
            **_review_cards(conn, user_id, documents),
            "repeated_misses": repeated_misses(conn, user_id),
        },
        "materials": build_materials(documents, week_start),
    }
