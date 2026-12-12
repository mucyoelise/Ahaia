"""Which topics each learner is "currently pursuing", and how they've arranged them.

`topics` stays a shared catalogue (any signed-in learner may add to it); this
module only stores each learner's relationship to those topics. Nothing is
added automatically — a topic shows up on the dashboard only because the learner
chose it (directly, or by filing one of their uploads under it).

Removing a topic from the list never touches attempt history or documents.
"""

import sqlite3

import quiz_bank

STATES = ("active", "paused", "completed")
UPDATABLE_FIELDS = ("state", "pinned", "goal_mastery", "target_date", "position")
MAX_TOPIC_NAME_LENGTH = 80


def init_learner_topic_tables(conn: sqlite3.Connection, ensure_column) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_topics (
            user_id INTEGER NOT NULL,
            topic_id INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'active',
            pinned BOOLEAN NOT NULL DEFAULT 0,
            position INTEGER NOT NULL DEFAULT 0,
            goal_mastery REAL,
            target_date TEXT,
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, topic_id),
            CHECK (state IN ('active', 'paused', 'completed')),
            CHECK (goal_mastery IS NULL OR (goal_mastery > 0 AND goal_mastery <= 1)),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (topic_id) REFERENCES topics (id)
        )
        """
    )
    # Which course/topic an uploaded document belongs to (learner's choice, optional).
    ensure_column(conn, "documents", "topic_id", "INTEGER REFERENCES topics (id)")
    conn.commit()


def normalize_topic_name(name) -> str:
    return " ".join(str(name or "").split())


def find_or_create_topic(conn: sqlite3.Connection, name: str):
    """Returns (topic_row_dict, created). Matching is case-insensitive so
    "calculus" and "Calculus" don't become two separate topics."""
    existing = conn.execute(
        "SELECT id, name FROM topics WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if existing:
        return {"id": existing[0], "name": existing[1]}, False
    cursor = conn.execute("INSERT INTO topics (name) VALUES (?)", (name,))
    conn.commit()
    return {"id": cursor.lastrowid, "name": name}, True


def topic_exists(conn: sqlite3.Connection, topic_id: int) -> bool:
    return conn.execute("SELECT 1 FROM topics WHERE id = ?", (topic_id,)).fetchone() is not None


def pursue_topic(conn: sqlite3.Connection, user_id: int, topic_id: int) -> bool:
    """Adds the topic as active. If it's already on the list, leaves it as is
    (so re-adding never silently un-pauses or un-completes it). Returns True if added."""
    next_position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM user_topics WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    cursor = conn.execute(
        """
        INSERT INTO user_topics (user_id, topic_id, position) VALUES (?, ?, ?)
        ON CONFLICT(user_id, topic_id) DO NOTHING
        """,
        (user_id, topic_id, next_position),
    )
    conn.commit()
    return cursor.rowcount > 0


def update_pursued_topic(conn: sqlite3.Connection, user_id: int, topic_id: int, changes: dict) -> bool:
    if not changes:
        return conn.execute(
            "SELECT 1 FROM user_topics WHERE user_id = ? AND topic_id = ?", (user_id, topic_id)
        ).fetchone() is not None
    assignments = ", ".join(f"{field} = ?" for field in changes)
    cursor = conn.execute(
        f"UPDATE user_topics SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND topic_id = ?",
        (*changes.values(), user_id, topic_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def reorder_pursued_topics(conn: sqlite3.Connection, user_id: int, topic_ids: list) -> None:
    for position, topic_id in enumerate(topic_ids):
        conn.execute(
            "UPDATE user_topics SET position = ? WHERE user_id = ? AND topic_id = ?",
            (position, user_id, topic_id),
        )
    conn.commit()


def stop_pursuing(conn: sqlite3.Connection, user_id: int, topic_id: int) -> bool:
    cursor = conn.execute(
        "DELETE FROM user_topics WHERE user_id = ? AND topic_id = ?", (user_id, topic_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def list_pursued_topics(conn: sqlite3.Connection, user_id: int, mastery_by_topic: dict, state=None) -> list:
    """Learner's topics in their chosen order (pinned first), each merged with
    quiz mastery and how many of their uploads are filed under it."""
    query = """
        SELECT ut.topic_id, t.name, ut.state, ut.pinned, ut.position, ut.goal_mastery,
               ut.target_date, ut.added_at,
               (SELECT COUNT(*) FROM documents d WHERE d.user_id = ut.user_id AND d.topic_id = ut.topic_id)
                   AS document_count
        FROM user_topics ut
        JOIN topics t ON t.id = ut.topic_id
        WHERE ut.user_id = ?
    """
    params = [user_id]
    if state:
        query += " AND ut.state = ?"
        params.append(state)
    query += " ORDER BY ut.pinned DESC, ut.position ASC, ut.added_at ASC"

    results = []
    for row in conn.execute(query, params).fetchall():
        mastery = mastery_by_topic.get(row[0], {})
        results.append(
            {
                "topic_id": row[0],
                "name": row[1],
                "state": row[2],
                "pinned": bool(row[3]),
                "position": row[4],
                "goal_mastery": row[5],
                "target_date": row[6],
                "added_at": row[7],
                "document_count": row[8],
                "mastery": mastery.get("mastery"),
                "status": mastery.get("status", "not_started"),
                "attempt_count": mastery.get("attempt_count", 0),
                "quiz_attempt_count": mastery.get("quiz_attempt_count", 0),
                "quick_check_count": mastery.get("quick_check_count", 0),
                "correct_count": mastery.get("correct_count", 0),
                "last_attempt_at": mastery.get("last_attempt_at"),
            }
        )
    return results


def set_document_topic(conn: sqlite3.Connection, user_id: int, document_id: int, topic_id) -> bool:
    cursor = conn.execute(
        "UPDATE documents SET topic_id = ? WHERE id = ? AND user_id = ?", (topic_id, document_id, user_id)
    )
    if cursor.rowcount:
        quiz_bank.sync_document(conn, document_id)  # its questions move to that topic
    conn.commit()
    return cursor.rowcount > 0
