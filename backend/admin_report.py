"""The admin report: how learners are doing across the site, narrowed by filters.

A "course" is a row in the shared `topics` catalogue. A learner is taking a course if
they added it to their topics, filed one of their uploads under it, or answered
questions about it. Admin accounts are never counted as learners.

With a course selected, every number (answers, cards, materials, mastery, last
activity) is about that course only. Without one, numbers cover everything.

Which courses a learner takes is always today's answer: the app doesn't record when a
course was dropped. As in learning_report.py, a card re-marked later only counts at
its latest mark, so activity in past periods can be undercounted, never invented.
"""

import csv
import io
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from learning_report import SQL_TIME_FORMAT, _utc_start_of, parse_tz_offset
from learning_report_pdf import STATUS_LABELS, _day

STATUSES = ("not_started", "learning", "improving", "mastered")
ACTIVITY = ("all", "active", "inactive")


class InvalidFilter(ValueError):
    """The message is safe to show to the admin."""


def _parse_day(raw, label: str):
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        raise InvalidFilter(f"{label} must be a date like 2026-01-31.") from None


def parse_filters(conn: sqlite3.Connection, args) -> dict:
    """Validates the query string. Anything unusable is an error rather than being
    ignored, so a report never silently covers more people than was asked for."""
    course = None
    if args.get("topic_id"):
        try:
            topic_id = int(args["topic_id"])
        except ValueError:
            raise InvalidFilter("That course doesn't exist.") from None
        row = conn.execute("SELECT id, name FROM topics WHERE id = ?", (topic_id,)).fetchone()
        if not row:
            raise InvalidFilter("That course doesn't exist.")
        course = {"topic_id": row[0], "name": row[1]}

    only_course = args.get("only_course") == "1"
    status = args.get("status") or None
    if status and status not in STATUSES:
        raise InvalidFilter(f"status must be one of: {', '.join(STATUSES)}.")
    if (status or only_course) and not course:
        raise InvalidFilter("Choose a course first to use that filter.")

    activity = args.get("activity") or "all"
    if activity not in ACTIVITY:
        raise InvalidFilter(f"activity must be one of: {', '.join(ACTIVITY)}.")

    start, end = _parse_day(args.get("start"), "Start date"), _parse_day(args.get("end"), "End date")
    if start and end and start > end:
        raise InvalidFilter("The start date must not be after the end date.")
    # Leaves room for the time zone shift and the "day after" boundary below.
    if any(day and not 1970 <= day.year <= 9000 for day in (start, end)):
        raise InvalidFilter("That date is out of range.")

    return {
        "course": course,
        "only_course": only_course,
        "status": status,
        "activity": activity,
        "start_date": start.isoformat() if start else None,
        "end_date": end.isoformat() if end else None,
        "search": (args.get("search") or "").strip(),
        "tz_offset": parse_tz_offset(args.get("tz_offset")),
    }


def _period_text(filters: dict) -> str:
    start, end = (filters[key] and _day(filters[key], "%d %b %Y") for key in ("start_date", "end_date"))
    if start and end:
        return start if start == end else f"{start} to {end}"
    if start:
        return f"Since {start}"
    return f"Up to {end}" if end else "All time"


def report_title(filters: dict) -> str:
    """e.g. "Software Engineering Student Report - Active, 17 Dec 2026 to 23 Dec 2026"."""
    course = filters["course"]
    details = []
    if filters["only_course"]:
        details.append("No other course")
    if filters["status"]:
        details.append(STATUS_LABELS[filters["status"]])
    if filters["activity"] != "all":
        details.append(filters["activity"].capitalize())
    if filters["search"]:
        details.append(f'Email contains "{filters["search"]}"')
    if filters["start_date"] or filters["end_date"]:
        details.append(_period_text(filters))
    title = f"{course['name'] if course else 'All Courses'} Student Report"
    return f"{title} - {', '.join(details)}" if details else title


def applied_filters(filters: dict) -> list:
    """Every filter with its setting, so a report always says who it does and doesn't cover."""
    course = filters["course"]
    rows = [("Course", course["name"] if course else "All courses")]
    if course:
        rows.append(("Students included", "Taking no other course" if filters["only_course"] else "Everyone taking it"))
        rows.append(("Status in course", STATUS_LABELS[filters["status"]] if filters["status"] else "Any"))
    rows.append(("Period", _period_text(filters)))
    rows.append(
        ("Activity in period", "Active or not" if filters["activity"] == "all" else f"{filters['activity'].capitalize()} only")
    )
    rows.append(("Student email", f'Contains "{filters["search"]}"' if filters["search"] else "Any"))
    return [{"label": label, "value": value} for label, value in rows]


def _answers(conn: sqlite3.Connection) -> list:
    """(user, course or None, is_correct, utc time) for quizzes and quick checks."""
    return conn.execute(
        """
        SELECT a.user_id, COALESCE(q.topic_id, a.kept_topic_id), a.is_correct, a.created_at
        FROM attempts a LEFT JOIN questions q ON q.id = a.question_id
        UNION ALL
        SELECT qa.user_id, d.topic_id, qa.is_correct, qa.created_at
        FROM quick_check_attempts qa
        LEFT JOIN documents d ON d.id = qa.document_id AND d.user_id = qa.user_id
        """
    ).fetchall()


def _marked_cards(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT cp.user_id, d.topic_id, cp.updated_at
        FROM card_progress cp JOIN documents d ON d.id = cp.document_id
        WHERE cp.status IS NOT NULL OR cp.saved = 1
        """
    ).fetchall()


def _opened_materials(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT dp.user_id, d.topic_id, dp.updated_at
        FROM document_position dp JOIN documents d ON d.id = dp.document_id
        """
    ).fetchall()


def _percent(correct: int, answered: int):
    return round(correct / answered * 100) if answered else None


def _average(values):
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def build_report(conn: sqlite3.Connection, filters: dict, compute_mastery, now=None) -> dict:
    """`compute_mastery(user_id, as_of=None)` is passed in by app.py, which owns it."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    tz_offset = filters["tz_offset"]
    start = end = None
    if filters["start_date"]:
        start = _utc_start_of(date.fromisoformat(filters["start_date"]), tz_offset)
    if filters["end_date"]:
        end = _utc_start_of(date.fromisoformat(filters["end_date"]) + timedelta(days=1), tz_offset)
    course_id = filters["course"]["topic_id"] if filters["course"] else None

    def in_period(timestamp):
        return bool(timestamp) and (not start or timestamp >= start) and (not end or timestamp < end)

    def in_course(topic_id):
        return course_id is None or topic_id == course_id

    course_names = dict(conn.execute("SELECT id, name FROM topics").fetchall())
    answers = _answers(conn)
    documents = conn.execute("SELECT user_id, topic_id FROM documents").fetchall()

    taking = defaultdict(set)
    for user_id, topic_id in conn.execute("SELECT user_id, topic_id FROM user_topics").fetchall():
        taking[user_id].add(topic_id)
    for user_id, topic_id in documents:
        taking[user_id].add(topic_id)
    for user_id, topic_id, _, _ in answers:
        taking[user_id].add(topic_id)

    # [answered, correct], per learner and course, inside the period.
    scores = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    cards, materials = defaultdict(int), defaultdict(int)
    last_active = {}

    def saw(user_id, timestamp):
        last_active[user_id] = max(last_active.get(user_id, ""), timestamp)

    for user_id, topic_id, is_correct, timestamp in answers:
        if in_course(topic_id) and in_period(timestamp):
            scores[user_id][topic_id][0] += 1
            scores[user_id][topic_id][1] += int(bool(is_correct))
            saw(user_id, timestamp)
    for user_id, topic_id, timestamp in _marked_cards(conn):
        if in_course(topic_id) and in_period(timestamp):
            cards[user_id] += 1
            saw(user_id, timestamp)
    for user_id, topic_id, timestamp in _opened_materials(conn):
        if in_course(topic_id) and in_period(timestamp):
            saw(user_id, timestamp)
    for user_id, topic_id in documents:
        if in_course(topic_id):
            materials[user_id] += 1

    students = []
    by_course = defaultdict(list)
    needle = filters["search"].lower()
    for user_id, email, created_at in conn.execute(
        "SELECT id, email, created_at FROM users WHERE role != 'admin' ORDER BY email"
    ).fetchall():
        courses = {topic_id for topic_id in taking[user_id] if topic_id in course_names}
        if course_id is not None and course_id not in courses:
            continue
        if filters["only_course"] and courses != {course_id}:
            continue
        if needle and needle not in email.lower():
            continue
        active = user_id in last_active
        if filters["activity"] != "all" and active != (filters["activity"] == "active"):
            continue

        mastery = {row["topic_id"]: row for row in compute_mastery(user_id, as_of=end)}
        status = mastery[course_id]["status"] if course_id is not None else None
        if filters["status"] and status != filters["status"]:
            continue

        shown = {course_id} if course_id is not None else courses
        for topic_id in shown:
            answered, correct = scores[user_id][topic_id]
            by_course[topic_id].append((answered, correct, mastery[topic_id]["mastery"], mastery[topic_id]["status"]))
        answered = sum(score[0] for score in scores[user_id].values())
        correct = sum(score[1] for score in scores[user_id].values())
        students.append(
            {
                "user_id": user_id,
                "email": email,
                "joined_at": created_at,
                "courses": sorted((course_names[t] for t in courses), key=str.lower),
                "answered": answered,
                "correct": correct,
                "accuracy": _percent(correct, answered),
                "cards_marked": cards[user_id],
                "materials": materials[user_id],
                "mastery": _average(mastery[t]["mastery"] for t in shown),
                "status": status,
                "active": active,
                "last_active_at": last_active.get(user_id),
            }
        )

    course_rows = []
    for topic_id, rows in by_course.items():
        answered, correct = sum(r[0] for r in rows), sum(r[1] for r in rows)
        course_rows.append(
            {
                "topic_id": topic_id,
                "name": course_names[topic_id],
                "students": len(rows),
                "answered": answered,
                "correct": correct,
                "accuracy": _percent(correct, answered),
                "average_mastery": _average(r[2] for r in rows),
                "mastered": sum(1 for r in rows if r[3] == "mastered"),
            }
        )
    course_rows.sort(key=lambda row: (-row["students"], row["name"].lower()))

    answered = sum(s["answered"] for s in students)
    correct = sum(s["correct"] for s in students)
    return {
        "generated_at": now.strftime(SQL_TIME_FORMAT),
        "title": report_title(filters),
        "filters": filters,
        "applied_filters": applied_filters(filters),
        "summary": {
            "students": len(students),
            "active_students": sum(1 for s in students if s["active"]),
            "answered": answered,
            "correct": correct,
            "accuracy": _percent(correct, answered),
            "average_mastery": _average(s["mastery"] for s in students),
        },
        "courses": course_rows,
        "students": students,
    }


def _csv_text(value: str) -> str:
    """Emails and course names are typed by users. Spreadsheets run cells starting with
    these characters as formulas, so mark them as plain text."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def render_csv(report: dict) -> bytes:
    """One row per learner."""
    course = report["filters"]["course"]
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        ["Email", "Joined (UTC)", "Courses", "Answers", "Correct", "Accuracy %", "Cards marked", "Materials",
         "Course mastery %" if course else "Average mastery %", "Course status", "Last active (UTC)"]
    )
    for s in report["students"]:
        writer.writerow(
            [
                _csv_text(s["email"]), s["joined_at"], _csv_text("; ".join(s["courses"])), s["answered"], s["correct"],
                "" if s["accuracy"] is None else s["accuracy"], s["cards_marked"], s["materials"],
                "" if s["mastery"] is None else round(s["mastery"] * 100),
                s["status"] or "", s["last_active_at"] or "",
            ]
        )
    return out.getvalue().encode("utf-8-sig")  # the BOM makes Excel read accents correctly


def filename(report: dict, extension: str) -> str:
    course = report["filters"]["course"]
    slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in course["name"].lower()) if course else "all-courses"
    slug = "-".join(part for part in slug.split("-") if part) or f"course-{course['topic_id']}"
    return f"ahaia-admin-report-{slug}-{report['generated_at'][:10]}.{extension}"
