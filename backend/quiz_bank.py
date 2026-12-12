"""The quiz bank behind the Quizzes page: `questions` and `options`.

Two kinds of question live there:
- made by hand on the Create Quiz page (`document_id` is NULL), shared by everyone who
  pursues the topic;
- written by the AI from an uploaded document (`document_id` set). Uploads are private,
  so only the document's owner ever gets these.

The document's own copy (document_cards.quick_checks_json, what the player uses) is the
source of truth for the second kind. `sync_document` mirrors it into the bank, so a
question is never stored twice and reports, re-uploads and deletions reach both places.

`question_filter` is the one rule for which questions a learner may get: topics they are
actively pursuing, and no one else's uploads.
"""

import json
import random
import sqlite3


def init_quiz_bank(conn: sqlite3.Connection, ensure_column) -> None:
    is_new = "document_id" not in {row[1] for row in conn.execute("PRAGMA table_info(questions)")}
    ensure_column(conn, "questions", "document_id", "INTEGER REFERENCES documents (id)")
    ensure_column(conn, "questions", "section_id", "TEXT")  # the topic inside the document
    ensure_column(conn, "questions", "question_index", "INTEGER")
    ensure_column(conn, "questions", "group_id", "TEXT")  # the source card
    # Filled in by detach_attempts when a question is removed but its answers are kept.
    ensure_column(conn, "attempts", "kept_question_text", "TEXT")
    ensure_column(conn, "attempts", "kept_topic_id", "INTEGER")
    ensure_column(conn, "attempts", "kept_topic_name", "TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_topic ON questions (topic_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_document ON questions (document_id)")
    if is_new:
        # One-time backfill: questions of documents filed before the bank held them.
        for (document_id,) in conn.execute("SELECT id FROM documents WHERE topic_id IS NOT NULL").fetchall():
            sync_document(conn, document_id)
    conn.commit()


# --- Keeping the bank in step with documents --------------------------------


def _key(text: str) -> str:
    return " ".join(text.split()).lower()


def sync_document(conn: sqlite3.Connection, document_id: int) -> None:
    """Makes the bank match the document's current questions and topic. Rows are matched
    by question text, so ids (and the answers given to them) survive re-chunking. The
    caller commits."""
    row = conn.execute(
        "SELECT d.topic_id, c.quick_checks_json FROM documents d JOIN document_cards c ON c.document_id = d.id"
        " WHERE d.id = ?",
        (document_id,),
    ).fetchone()
    topic_id, quick_checks = (row[0], json.loads(row[1])) if row else (None, {})

    stored = {
        _key(text): question_id
        for question_id, text in conn.execute(
            "SELECT id, text FROM questions WHERE document_id = ?", (document_id,)
        ).fetchall()
    }
    reported, seen = [], set()
    for section_id, questions in quick_checks.items():
        for index, question in enumerate(questions):
            key = _key(question["question"])
            if key in seen:
                continue  # the same question in two sections: once in the bank is enough
            seen.add(key)
            question_id = stored.get(key)
            if question.get("hidden"):
                if question_id is not None:
                    reported.append(question_id)
                continue
            place = (topic_id, section_id, index, question.get("group_id"))
            if question_id is not None:
                conn.execute(
                    "UPDATE questions SET topic_id = ?, section_id = ?, question_index = ?, group_id = ? WHERE id = ?",
                    (*place, question_id),
                )
                del stored[key]
            elif topic_id is not None:
                _insert_question(conn, document_id, question, place)

    # A reported question must not count against the learner; one that merely
    # disappeared (its card changed) was still honestly answered.
    _delete_attempts(conn, reported)
    delete_questions(conn, reported)
    gone = [question_id for question_id in stored.values() if question_id not in reported]
    detach_attempts(conn, gone)
    delete_questions(conn, gone)


def _insert_question(conn, document_id, question, place) -> None:
    question_id = conn.execute(
        "INSERT INTO questions (text, document_id, topic_id, section_id, question_index, group_id)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (question["question"], document_id, *place),
    ).lastrowid
    conn.executemany(
        "INSERT INTO options (question_id, text, is_correct, explanation) VALUES (?, ?, ?, ?)",
        [
            (question_id, option, index == question["correct_index"],
             question["explanation"] if index == question["correct_index"] else None)
            for index, option in enumerate(question["options"])
        ],
    )


def remove_document(conn: sqlite3.Connection, document_id: int) -> None:
    """The document is being deleted: its questions go, and so do the answers to them."""
    ids = [row[0] for row in conn.execute("SELECT id FROM questions WHERE document_id = ?", (document_id,))]
    _delete_attempts(conn, ids)
    delete_questions(conn, ids)


def clear_document_attempts(conn: sqlite3.Connection, user_id: int, document_id: int) -> None:
    conn.execute(
        "DELETE FROM attempts WHERE user_id = ? AND question_id IN (SELECT id FROM questions WHERE document_id = ?)",
        (user_id, document_id),
    )


def detach_attempts(conn: sqlite3.Connection, question_ids: list, removed_topic: str = None) -> int:
    """Keeps the answers to questions about to be deleted, with the text needed to show
    them. Their question id is made negative: SQLite reuses ids, and an old answer must
    never turn up under a new question. `removed_topic` names a topic that is going too."""
    count = 0
    for question_id in question_ids:
        count += conn.execute(
            """
            UPDATE attempts SET question_id = -question_id, kept_topic_name = ?,
                kept_question_text = (SELECT text FROM questions WHERE id = ?),
                kept_topic_id = CASE WHEN ? IS NULL THEN (SELECT topic_id FROM questions WHERE id = ?) END
            WHERE question_id = ?
            """,
            (removed_topic, question_id, removed_topic, question_id, question_id),
        ).rowcount
    return count


def _delete_attempts(conn, question_ids: list) -> None:
    conn.executemany("DELETE FROM attempts WHERE question_id = ?", [(i,) for i in question_ids])


def delete_questions(conn, question_ids: list) -> None:
    ids = [(i,) for i in question_ids]
    conn.executemany("DELETE FROM options WHERE question_id = ?", ids)
    conn.executemany("DELETE FROM user_stats WHERE question_id = ?", ids)
    conn.executemany("DELETE FROM questions WHERE id = ?", ids)


# --- What a learner may be asked --------------------------------------------


def question_filter(user_id: int):
    """(SQL condition on `q`, parameters)."""
    return (
        """q.topic_id IN (SELECT topic_id FROM user_topics WHERE user_id = ? AND state = 'active')
           AND (q.document_id IS NULL OR q.document_id IN (SELECT id FROM documents WHERE user_id = ?))""",
        [user_id, user_id],
    )


def list_questions(conn: sqlite3.Connection, user_id: int, topic_id: int = None, search: str = None) -> list:
    """Every question the learner may get, with its options."""
    condition, params = question_filter(user_id)
    if topic_id is not None:
        condition += " AND q.topic_id = ?"
        params.append(topic_id)
    if search:
        condition += " AND q.text LIKE ?"
        params.append(f"%{search}%")
    rows = _dicts(conn.execute(
        f"SELECT q.*, t.name AS topic_name FROM questions q JOIN topics t ON t.id = q.topic_id WHERE {condition}"
        " ORDER BY q.id",
        params,
    ))
    for row in rows:
        row["options"] = _dicts(conn.execute("SELECT * FROM options WHERE question_id = ? ORDER BY id", (row["id"],)))
    return rows


def random_quiz(conn: sqlite3.Connection, user_id: int, count: int, topic_id: int = None) -> list:
    """Like the quick checks, a quiz never carries its answers: which option is right and
    why comes back only once the learner has answered."""
    questions = list_questions(conn, user_id, topic_id)
    chosen = random.sample(questions, min(count, len(questions)))
    for question in chosen:
        if question["document_id"] is not None:
            random.shuffle(question["options"])  # the AI tends to put the right one first
        question["options"] = [{"id": o["id"], "text": o["text"]} for o in question["options"]]
    return chosen


def count_by_topic(conn: sqlite3.Connection, user_id: int) -> dict:
    condition, params = question_filter(user_id)
    return dict(conn.execute(
        f"SELECT q.topic_id, COUNT(*) FROM questions q WHERE {condition} GROUP BY q.topic_id", params
    ).fetchall())


def count_by_document(conn: sqlite3.Connection, user_id: int) -> dict:
    return dict(conn.execute(
        "SELECT q.document_id, COUNT(*) FROM questions q JOIN documents d ON d.id = q.document_id"
        " WHERE d.user_id = ? GROUP BY q.document_id", (user_id,)
    ).fetchall())


def can_answer(conn: sqlite3.Connection, user_id: int, question_id: int) -> bool:
    """False for questions from someone else's upload. The topic isn't checked again
    here, so pausing it halfway through a quiz doesn't lose the answer."""
    row = conn.execute(
        "SELECT d.id, d.user_id, q.document_id FROM questions q LEFT JOIN documents d ON d.id = q.document_id"
        " WHERE q.id = ?",
        (question_id,),
    ).fetchone()
    return row is not None and (row[2] is None or row[1] == user_id)


def list_attempts(conn: sqlite3.Connection, user_id: int, topic_id: int = None) -> list:
    """Newest first. Answers to a removed topic's questions are included (they count in
    the totals) and marked `topic_removed`, so lists can leave them out."""
    sql = """
        SELECT a.*, COALESCE(q.text, a.kept_question_text) AS question_text,
               CASE WHEN a.kept_topic_name IS NOT NULL THEN 'Removed topic' ELSE t.name END AS topic_name,
               a.kept_topic_name IS NOT NULL AS topic_removed,
               o.text AS selected_option_text
        FROM attempts a
        LEFT JOIN questions q ON q.id = a.question_id
        LEFT JOIN topics t ON t.id = COALESCE(q.topic_id, a.kept_topic_id)
        LEFT JOIN options o ON o.id = a.selected_option_id AND o.question_id = a.question_id
        WHERE a.user_id = ? AND (q.id IS NOT NULL OR a.kept_question_text IS NOT NULL)
    """
    params = [user_id]
    if topic_id is not None:
        sql += " AND COALESCE(q.topic_id, a.kept_topic_id) = ?"
        params.append(topic_id)
    rows = _dicts(conn.execute(sql + " ORDER BY a.created_at DESC, a.id DESC", params))
    for row in rows:
        row["topic_removed"] = bool(row["topic_removed"])
        for column in ("kept_question_text", "kept_topic_id", "kept_topic_name"):
            del row[column]
    return rows


def _dicts(cursor) -> list:
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]
