"""Persistence for saved documents, chunked cards, and per-student progress.

Design choice: the chunked topics/cards are stored as a single JSON blob per
document (`document_cards.topics_json`), not normalized into topic/card/block
tables. Reasoning:
  - The player always reads the *entire* document at once to build the playback
    sequence; nothing ever queries individual cards/blocks by field, so a
    normalized schema buys no query flexibility here.
  - The content shape (typed blocks: paragraph/list_item/table/subheading/notes)
    already has a stable, nested JSON form from the chunker (backend/chunking) —
    reconstructing that exactly from several linked tables would be extra
    surface area for bugs with no real benefit.
  - Progress (card_progress, document_position) is the part that genuinely needs
    row-level querying (per student, per logical card) and *is* a real table.
  - Keeping content as JSON also means step 5 (LLM rewrites) can update it
    without a schema migration.

Privacy rule from the plan: only the chunked result is ever stored. The
original uploaded file/pasted text never touches the database — only a SHA-256
hash of it (`content_hash`), computed once in the /api/documents/chunk route
while the bytes are briefly in memory, used solely to detect "you already
uploaded this" without keeping the file itself.
"""

import hashlib
import json
import sqlite3

import quiz_bank
from chunking.merging import merge_plan
from chunking.packing import pack_topics


def compute_content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    """Safe, idempotent migration: SQLite has no "ADD COLUMN IF NOT EXISTS" that
    works across the versions we care about, so check PRAGMA table_info first."""
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_documents_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            source_type TEXT NOT NULL,
            layout TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            card_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_studied_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_user_hash ON documents (user_id, content_hash)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS document_cards (
            document_id INTEGER PRIMARY KEY,
            topics_json TEXT NOT NULL,
            warnings_json TEXT NOT NULL DEFAULT '[]',
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )
    # Step 5 (LLM layer) additions — additive migrations onto an existing table.
    _ensure_column(conn, "document_cards", "enhancement_json", "TEXT NOT NULL DEFAULT '{}'")
    _ensure_column(conn, "document_cards", "quick_checks_json", "TEXT NOT NULL DEFAULT '{}'")
    _ensure_column(conn, "document_cards", "explain_simpler_json", "TEXT NOT NULL DEFAULT '{}'")
    # {"target": how many questions, "done": whether every attempt was made} (llm/jobs.py).
    _ensure_column(conn, "document_cards", "question_state_json", "TEXT NOT NULL DEFAULT '{}'")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id INTEGER PRIMARY KEY,
            ai_consent TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            CHECK (ai_consent IN ('accepted', 'declined') OR ai_consent IS NULL),
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS card_progress (
            user_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            group_id TEXT NOT NULL,
            status TEXT,
            saved BOOLEAN NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, document_id, group_id),
            CHECK (status IN ('got_it', 'confused') OR status IS NULL),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS document_position (
            user_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            last_card_index INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, document_id),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )
    # Which item the student was on, by identity rather than index — a flat index
    # shifts as soon as AI quick-check items are inserted between topics, so it's
    # only kept as a fallback. JSON: {"kind": "card", "group_id", "part_number"} or
    # {"kind": "topic_intro" | "quiz_check", "topic_id"}.
    _ensure_column(conn, "document_position", "last_anchor_json", "TEXT")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quiz_answers (
            user_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            topic_id TEXT NOT NULL,
            question_index INTEGER NOT NULL,
            selected_index INTEGER NOT NULL,
            is_correct BOOLEAN NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, document_id, topic_id, question_index),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )

    # Every quick-check answer ever given (quiz_answers only keeps the latest one per
    # question). This history is what feeds topic understanding, so a wrong answer
    # followed by a right one on retry counts as both, in order.
    has_attempt_log = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'quick_check_attempts'"
    ).fetchone()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quick_check_attempts (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            topic_id TEXT NOT NULL,
            question_index INTEGER NOT NULL,
            selected_index INTEGER NOT NULL,
            is_correct BOOLEAN NOT NULL,
            context TEXT NOT NULL DEFAULT 'topic',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            CHECK (context IN ('topic', 'review', 'final')),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_quick_check_attempts_user ON quick_check_attempts (user_id, created_at)"
    )
    if not has_attempt_log:
        # One-time backfill so answers given before this table existed still count.
        conn.execute(
            """
            INSERT INTO quick_check_attempts
                (user_id, document_id, topic_id, question_index, selected_index, is_correct, created_at)
            SELECT user_id, document_id, topic_id, question_index, selected_index, is_correct, updated_at
            FROM quiz_answers
            """
        )

    # Learner reports of a bad question, kept for whoever reviews AI quality.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quick_check_flags (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            topic_id TEXT NOT NULL,
            question_index INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            reason TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (document_id) REFERENCES documents (id)
        )
        """
    )

    conn.commit()


MIN_QUESTIONS = 4  # per document; llm/questions.py decides the exact number
QUICK_CHECK_CONTEXTS = ("topic", "review", "final")


def public_quick_check(questions) -> list:
    """What the learner's browser gets *before* answering: no correct answer and no
    explanation (those come back from the answer endpoint). Reported questions are
    left out, and each keeps its stored `index` so answers never shift onto the
    wrong question when one is removed."""
    return [
        {
            "index": index,
            "question": q["question"],
            "options": q["options"],
            "group_id": q.get("group_id"),
        }
        for index, q in enumerate(questions or [])
        if not q.get("hidden")
    ]


def _quiz_result(question: dict, selected_index: int, is_correct: bool) -> dict:
    return {
        "selected_index": selected_index,
        "correct": bool(is_correct),
        "correct_index": question["correct_index"],
        "explanation": question["explanation"],
    }


def _count_logical_cards(topics: list) -> int:
    group_ids = {card.get("group_id", card.get("id")) for topic in topics for card in topic.get("cards", [])}
    return len(group_ids)


def find_document_by_hash(conn: sqlite3.Connection, user_id: int, content_hash: str):
    row = conn.execute(
        "SELECT id FROM documents WHERE user_id = ? AND content_hash = ?",
        (user_id, content_hash),
    ).fetchone()
    return row["id"] if row else None


def create_document(
    conn: sqlite3.Connection,
    user_id: int,
    title: str,
    source_type: str,
    layout: str,
    content_hash: str,
    topics: list,
    warnings: list,
    topic_id=None,
) -> int:
    card_count = _count_logical_cards(topics)
    cursor = conn.execute(
        """
        INSERT INTO documents (user_id, title, source_type, layout, content_hash, card_count, last_studied_at, topic_id)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
        """,
        (user_id, title, source_type, layout, content_hash, card_count, topic_id),
    )
    document_id = cursor.lastrowid

    conn.execute(
        "INSERT INTO document_cards (document_id, topics_json, warnings_json) VALUES (?, ?, ?)",
        (document_id, json.dumps(topics), json.dumps(warnings or [])),
    )
    conn.execute(
        "INSERT INTO document_position (user_id, document_id, last_card_index) VALUES (?, ?, 0)",
        (user_id, document_id),
    )
    conn.commit()
    return document_id


def get_document_detail(conn: sqlite3.Connection, user_id: int, document_id: int):
    doc = conn.execute(
        """
        SELECT d.*, t.name AS topic_name FROM documents d
        LEFT JOIN topics t ON t.id = d.topic_id
        WHERE d.id = ? AND d.user_id = ?
        """,
        (document_id, user_id),
    ).fetchone()
    if not doc:
        return None

    cards_row = conn.execute(
        "SELECT topics_json, warnings_json, enhancement_json, quick_checks_json FROM document_cards WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    topics = json.loads(cards_row["topics_json"]) if cards_row else []
    warnings = json.loads(cards_row["warnings_json"]) if cards_row else []
    enhancement = json.loads(cards_row["enhancement_json"]) if cards_row else {}
    quick_checks = json.loads(cards_row["quick_checks_json"]) if cards_row else {}

    progress_rows = conn.execute(
        "SELECT group_id, status, saved FROM card_progress WHERE user_id = ? AND document_id = ?",
        (user_id, document_id),
    ).fetchall()
    # Packing (chunking/packing.py) merges continuation groups and paginates the
    # original and the simplified text separately, so cards always match what the
    # student sees. `alias` points merged-away group ids at the group that now holds
    # their content, so their progress, quick checks and resume position follow.
    topics, alias = pack_topics(topics, enhancement)
    progress_by_group = _progress_with_aliases(
        {row["group_id"]: {"status": row["status"], "saved": bool(row["saved"])} for row in progress_rows},
        alias,
    )

    for topic in topics:
        topic["card_merges"] = merge_plan(topic)
        for card in topic["cards"] + (topic.get("simplified_cards") or []):
            progress = progress_by_group.get(card.get("group_id"), {"status": None, "saved": False})
            card["status"] = progress["status"]
            card["saved"] = progress["saved"]

        questions = quick_checks.get(topic["id"])
        if questions is not None:
            topic["quick_check"] = [
                {**q, "group_id": alias.get(q["group_id"], q["group_id"])} for q in public_quick_check(questions)
            ]
        else:
            topic["quick_check"] = None

    quiz_results = get_quiz_results(conn, user_id, document_id, quick_checks)

    position_row = conn.execute(
        "SELECT last_card_index, last_anchor_json FROM document_position WHERE user_id = ? AND document_id = ?",
        (user_id, document_id),
    ).fetchone()
    last_card_index = position_row["last_card_index"] if position_row else 0
    last_position = (
        json.loads(position_row["last_anchor_json"]) if position_row and position_row["last_anchor_json"] else None
    )
    if isinstance(last_position, dict) and last_position.get("group_id") in alias:
        last_position = {**last_position, "group_id": alias[last_position["group_id"]], "part_number": 1}

    return {
        "id": doc["id"],
        "title": doc["title"],
        "source_type": doc["source_type"],
        "layout": doc["layout"],
        "created_at": doc["created_at"],
        "last_studied_at": doc["last_studied_at"],
        "card_count": doc["card_count"],
        "topic_id": doc["topic_id"],
        "topic_name": doc["topic_name"],
        "topics": topics,
        "warnings": warnings,
        "last_card_index": last_card_index,
        "last_position": last_position,
        "quiz_results": quiz_results,
    }


def _progress_with_aliases(progress_by_group: dict, alias: dict) -> dict:
    """A merged group keeps its own mark; if it has none it takes the mark of a group
    merged into it. Saved is kept if any of them was saved."""
    result = {gid: dict(p) for gid, p in progress_by_group.items() if gid not in alias}
    for gid, progress in progress_by_group.items():
        target = alias.get(gid)
        if target is None:
            continue
        current = result.setdefault(target, {"status": None, "saved": False})
        current["status"] = current["status"] or progress["status"]
        current["saved"] = current["saved"] or progress["saved"]
    return result


def list_documents(conn: sqlite3.Connection, user_id: int) -> list:
    docs = conn.execute(
        """
        SELECT d.*, t.name AS topic_name FROM documents d
        LEFT JOIN topics t ON t.id = d.topic_id
        WHERE d.user_id = ? ORDER BY COALESCE(d.last_studied_at, d.created_at) DESC
        """,
        (user_id,),
    ).fetchall()

    results = []
    for doc in docs:
        question_count = sum(count_visible_questions(conn, doc["id"]).values())
        card_count, stats = _packed_progress_stats(conn, user_id, doc["id"], doc["card_count"])
        quiz_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS answered,
                SUM(CASE WHEN is_correct = 1 THEN 1 ELSE 0 END) AS correct
            FROM quiz_answers WHERE user_id = ? AND document_id = ?
            """,
            (user_id, doc["id"]),
        ).fetchone()
        results.append(
            {
                "id": doc["id"],
                "title": doc["title"],
                "source_type": doc["source_type"],
                "layout": doc["layout"],
                "created_at": doc["created_at"],
                "last_studied_at": doc["last_studied_at"],
                "card_count": card_count,
                "topic_id": doc["topic_id"],
                "topic_name": doc["topic_name"],
                "understood_count": stats["understood"],
                "confused_count": stats["confused"],
                "saved_count": stats["saved"],
                "question_count": question_count,
                # Every attempt was made and the material still gave fewer than the minimum.
                "questions_limited": bool(load_question_state(conn, doc["id"]).get("done"))
                and question_count < MIN_QUESTIONS,
                "quiz_answered_count": quiz_stats["answered"] or 0,
                "quiz_correct_count": quiz_stats["correct"] or 0,
            }
        )
    return results


def _packed_progress_stats(conn: sqlite3.Connection, user_id: int, document_id: int, stored_count: int):
    """Card count and progress counts as the learner sees them: groups merged on
    display (chunking/packing.py) count once, with their progress combined."""
    rows = conn.execute(
        "SELECT group_id, status, saved FROM card_progress WHERE user_id = ? AND document_id = ?",
        (user_id, document_id),
    ).fetchall()
    progress = {row["group_id"]: {"status": row["status"], "saved": bool(row["saved"])} for row in rows}

    topics = load_raw_topics(conn, document_id)
    if topics is None:
        card_count, alias = stored_count, {}
    else:
        packed, alias = pack_topics(topics)
        card_count = len({card["group_id"] for topic in packed for card in topic["cards"]})
    merged = _progress_with_aliases(progress, alias)
    return card_count, {
        "understood": sum(1 for p in merged.values() if p["status"] == "got_it"),
        "confused": sum(1 for p in merged.values() if p["status"] == "confused"),
        "saved": sum(1 for p in merged.values() if p["saved"]),
    }


def rename_document(conn: sqlite3.Connection, user_id: int, document_id: int, title: str) -> bool:
    cursor = conn.execute(
        "UPDATE documents SET title = ? WHERE id = ? AND user_id = ?", (title, document_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def delete_document(conn: sqlite3.Connection, user_id: int, document_id: int) -> bool:
    owned = conn.execute(
        "SELECT id FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id)
    ).fetchone()
    if not owned:
        return False

    conn.execute("DELETE FROM card_progress WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM document_position WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM quiz_answers WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM quick_check_attempts WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM quick_check_flags WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    quiz_bank.remove_document(conn, document_id)
    conn.execute("DELETE FROM document_cards WHERE document_id = ?", (document_id,))
    conn.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id))
    conn.commit()
    return True


def reset_progress(
    conn: sqlite3.Connection, user_id: int, document_id: int, topics=None, warnings=None
) -> bool:
    """Wipes the learner's progress. When `topics` is given ("start fresh" after
    re-uploading the same file), the stored cards are replaced by the freshly
    chunked ones, so improvements to chunking reach documents saved earlier.
    AI simplifications and quick checks are keyed by the old card/topic ids, so
    they are dropped along with the old cards."""
    owned = conn.execute(
        "SELECT id FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id)
    ).fetchone()
    if not owned:
        return False

    quiz_bank.clear_document_attempts(conn, user_id, document_id)
    if topics is not None:
        conn.execute(
            """
            UPDATE document_cards
            SET topics_json = ?, warnings_json = ?, enhancement_json = '{}', quick_checks_json = '{}',
                question_state_json = '{}'
            WHERE document_id = ?
            """,
            (json.dumps(topics), json.dumps(warnings or []), document_id),
        )
        conn.execute(
            "UPDATE documents SET card_count = ? WHERE id = ?",
            (_count_logical_cards(topics), document_id),
        )
        quiz_bank.sync_document(conn, document_id)

    conn.execute("DELETE FROM card_progress WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM quiz_answers WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute("DELETE FROM quick_check_attempts WHERE user_id = ? AND document_id = ?", (user_id, document_id))
    conn.execute(
        """
        INSERT INTO document_position (user_id, document_id, last_card_index, last_anchor_json, updated_at)
        VALUES (?, ?, 0, NULL, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, document_id)
        DO UPDATE SET last_card_index = 0, last_anchor_json = NULL, updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, document_id),
    )
    conn.commit()
    return True


def update_progress(
    conn: sqlite3.Connection,
    user_id: int,
    document_id: int,
    group_id: str,
    status,
    saved,
    status_provided: bool,
    saved_provided: bool,
) -> dict:
    existing = conn.execute(
        "SELECT status, saved FROM card_progress WHERE user_id = ? AND document_id = ? AND group_id = ?",
        (user_id, document_id, group_id),
    ).fetchone()

    new_status = status if status_provided else (existing["status"] if existing else None)
    new_saved = bool(saved) if saved_provided else bool(existing["saved"]) if existing else False

    conn.execute(
        """
        INSERT INTO card_progress (user_id, document_id, group_id, status, saved, updated_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, document_id, group_id)
        DO UPDATE SET status = excluded.status, saved = excluded.saved, updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, document_id, group_id, new_status, int(new_saved)),
    )
    conn.execute("UPDATE documents SET last_studied_at = CURRENT_TIMESTAMP WHERE id = ?", (document_id,))
    conn.commit()
    return {"group_id": group_id, "status": new_status, "saved": new_saved}


def update_position(
    conn: sqlite3.Connection, user_id: int, document_id: int, last_card_index: int, anchor: dict = None
) -> None:
    anchor_json = json.dumps(anchor) if anchor else None
    conn.execute(
        """
        INSERT INTO document_position (user_id, document_id, last_card_index, last_anchor_json, updated_at)
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, document_id)
        DO UPDATE SET last_card_index = excluded.last_card_index, last_anchor_json = excluded.last_anchor_json,
                      updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, document_id, last_card_index, anchor_json),
    )
    conn.execute("UPDATE documents SET last_studied_at = CURRENT_TIMESTAMP WHERE id = ?", (document_id,))
    conn.commit()


def is_document_owner(conn: sqlite3.Connection, user_id: int, document_id: int) -> bool:
    row = conn.execute(
        "SELECT id FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id)
    ).fetchone()
    return row is not None


def get_quiz_answers(conn: sqlite3.Connection, user_id: int, document_id: int) -> dict:
    """Returns {topic_id: [selected_index_or_None, ...]} (latest answer per question)."""
    rows = conn.execute(
        "SELECT topic_id, question_index, selected_index FROM quiz_answers WHERE user_id = ? AND document_id = ?",
        (user_id, document_id),
    ).fetchall()

    by_topic: dict = {}
    for row in rows:
        by_topic.setdefault(row["topic_id"], {})[row["question_index"]] = row["selected_index"]

    answers = {}
    for topic_id, by_index in by_topic.items():
        length = max(by_index.keys()) + 1
        answers[topic_id] = [by_index.get(i) for i in range(length)]
    return answers


def get_quiz_results(conn: sqlite3.Connection, user_id: int, document_id: int, quick_checks: dict = None) -> dict:
    """Latest answer per question, with the correct answer and explanation — safe to
    send because the learner has already answered. Shape:
    {topic_id: {str(question_index): {selected_index, correct, correct_index, explanation}}}"""
    if quick_checks is None:
        _, quick_checks = load_enhancement_state(conn, document_id)
    rows = conn.execute(
        "SELECT topic_id, question_index, selected_index, is_correct FROM quiz_answers WHERE user_id = ? AND document_id = ?",
        (user_id, document_id),
    ).fetchall()

    results: dict = {}
    for row in rows:
        questions = quick_checks.get(row["topic_id"]) or []
        if not (0 <= row["question_index"] < len(questions)) or questions[row["question_index"]].get("hidden"):
            continue
        results.setdefault(row["topic_id"], {})[str(row["question_index"])] = _quiz_result(
            questions[row["question_index"]], row["selected_index"], row["is_correct"]
        )
    return results


def save_quiz_answer(
    conn: sqlite3.Connection,
    user_id: int,
    document_id: int,
    topic_id: str,
    question_index: int,
    selected_index: int,
    context: str = "topic",
):
    """Grades the answer server-side (the browser never has the correct answer until
    it has answered), keeps it as the latest answer, and appends it to the history
    that topic understanding is calculated from. Returns the result (correct answer
    + explanation), or None if the question doesn't exist or was reported."""
    cards_row = conn.execute(
        "SELECT quick_checks_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    questions = json.loads(cards_row["quick_checks_json"]).get(topic_id) if cards_row else None
    if not questions or not (0 <= question_index < len(questions)):
        return None
    question = questions[question_index]
    if question.get("hidden") or not (0 <= selected_index < len(question["options"])):
        return None

    is_correct = selected_index == question["correct_index"]
    conn.execute(
        """
        INSERT INTO quiz_answers (user_id, document_id, topic_id, question_index, selected_index, is_correct, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, document_id, topic_id, question_index)
        DO UPDATE SET selected_index = excluded.selected_index, is_correct = excluded.is_correct, updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, document_id, topic_id, question_index, selected_index, int(is_correct)),
    )
    conn.execute(
        """
        INSERT INTO quick_check_attempts
            (user_id, document_id, topic_id, question_index, selected_index, is_correct, context)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, document_id, topic_id, question_index, selected_index, int(is_correct), context),
    )
    conn.execute("UPDATE documents SET last_studied_at = CURRENT_TIMESTAMP WHERE id = ?", (document_id,))
    conn.commit()
    return _quiz_result(question, selected_index, is_correct)


def flag_quick_check_question(
    conn: sqlite3.Connection, user_id: int, document_id: int, topic_id: str, question_index: int, reason
):
    """A learner reported a question as wrong or unclear: hide it (indexes of the
    others stay the same), record the report, and drop its answers so a bad question
    never counts against their understanding. Returns the hidden question, or None."""
    _begin(conn)
    cards_row = conn.execute(
        "SELECT quick_checks_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    quick_checks = json.loads(cards_row["quick_checks_json"]) if cards_row else {}
    questions = quick_checks.get(topic_id)
    if not questions or not (0 <= question_index < len(questions)) or questions[question_index].get("hidden"):
        return None

    question = questions[question_index]
    question["hidden"] = True
    conn.execute(
        "UPDATE document_cards SET quick_checks_json = ? WHERE document_id = ?",
        (json.dumps(quick_checks), document_id),
    )
    conn.execute(
        """
        INSERT INTO quick_check_flags (user_id, document_id, topic_id, question_index, question_text, reason)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, document_id, topic_id, question_index, question["question"], reason),
    )
    for table in ("quiz_answers", "quick_check_attempts"):
        conn.execute(
            f"DELETE FROM {table} WHERE user_id = ? AND document_id = ? AND topic_id = ? AND question_index = ?",
            (user_id, document_id, topic_id, question_index),
        )
    quiz_bank.sync_document(conn, document_id)
    # Not "done" any more: if no replacement can be written now, the next job tries.
    state = load_question_state(conn, document_id)
    if state:
        conn.execute(
            "UPDATE document_cards SET question_state_json = ? WHERE document_id = ?",
            (json.dumps({**state, "done": False}), document_id),
        )
    conn.commit()
    return question


def append_quick_check_questions(
    conn: sqlite3.Connection, document_id: int, topic_id: str, new_questions: list, max_visible: int
) -> int:
    """Adds questions to one section, skipping any the document has already had
    (including reported ones), up to `max_visible` shown questions in the whole
    document. Appending — never inserting — keeps every existing question's index
    stable. Returns how many were added."""
    _begin(conn)
    cards_row = conn.execute(
        "SELECT quick_checks_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    # The document may have been deleted or re-chunked while the AI was writing.
    if not cards_row or topic_id not in {t["id"] for t in load_raw_topics(conn, document_id)}:
        conn.rollback()
        return 0
    quick_checks = json.loads(cards_row["quick_checks_json"])
    questions = quick_checks.get(topic_id) or []
    everything = [q for section in quick_checks.values() for q in section]
    seen = {q["question"].strip().lower() for q in everything}
    visible = sum(1 for q in everything if not q.get("hidden"))

    added = 0
    for candidate in new_questions:
        if visible >= max_visible:
            break
        key = candidate["question"].strip().lower()
        if key in seen:
            continue
        questions.append(candidate)
        seen.add(key)
        visible += 1
        added += 1

    if added:
        quick_checks[topic_id] = questions
        conn.execute(
            "UPDATE document_cards SET quick_checks_json = ? WHERE document_id = ?",
            (json.dumps(quick_checks), document_id),
        )
        quiz_bank.sync_document(conn, document_id)
    conn.commit()
    return added


def _begin(conn: sqlite3.Connection) -> None:
    """Takes the write lock before reading, for updates of a whole JSON column: a job
    and a request working on the same document must not overwrite each other."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


def count_visible_questions(conn: sqlite3.Connection, document_id: int) -> dict:
    """{section id: number of questions shown}."""
    _, quick_checks = load_enhancement_state(conn, document_id)
    return {section: sum(1 for q in questions if not q.get("hidden")) for section, questions in quick_checks.items()}


def load_question_state(conn: sqlite3.Connection, document_id: int) -> dict:
    row = conn.execute(
        "SELECT question_state_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def save_question_state(conn: sqlite3.Connection, document_id: int, state: dict) -> None:
    conn.execute(
        "UPDATE document_cards SET question_state_json = ? WHERE document_id = ?", (json.dumps(state), document_id)
    )
    conn.commit()


def has_withdrawn_consent(conn: sqlite3.Connection, document_id: int) -> bool:
    """The owner switched AI off: a running job sends nothing more."""
    return conn.execute(
        "SELECT 1 FROM documents d JOIN user_settings s ON s.user_id = d.user_id"
        " WHERE d.id = ? AND s.ai_consent = 'declined'",
        (document_id,),
    ).fetchone() is not None


def list_filed_documents(conn: sqlite3.Connection, user_id: int) -> list:
    return [row[0] for row in conn.execute(
        "SELECT id FROM documents WHERE user_id = ? AND topic_id IS NOT NULL ORDER BY last_studied_at DESC", (user_id,)
    ).fetchall()]


# --- LLM layer (step 5) -----------------------------------------------------


def load_raw_topics(conn: sqlite3.Connection, document_id: int):
    """Topics with no progress/enhancement overlay — what the background
    enhancement job reads; it works on the source content, not a per-user view."""
    row = conn.execute(
        "SELECT topics_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    return json.loads(row["topics_json"]) if row else None


def load_enhancement_state(conn: sqlite3.Connection, document_id: int):
    row = conn.execute(
        "SELECT enhancement_json, quick_checks_json FROM document_cards WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    if not row:
        return {}, {}
    return json.loads(row["enhancement_json"]), json.loads(row["quick_checks_json"])


def add_enhancement(conn: sqlite3.Connection, document_id: int, topic_id: str, cards: dict) -> None:
    """Stores newly written AI text, and marks the section as having been through the AI
    (an empty question list rather than none)."""
    _begin(conn)
    enhancement, quick_checks = load_enhancement_state(conn, document_id)
    quick_checks.setdefault(topic_id, [])
    save_enhancement_state(conn, document_id, {**enhancement, **cards}, quick_checks)


def save_enhancement_state(conn: sqlite3.Connection, document_id: int, enhancement: dict, quick_checks: dict) -> None:
    conn.execute(
        "UPDATE document_cards SET enhancement_json = ?, quick_checks_json = ? WHERE document_id = ?",
        (json.dumps(enhancement), json.dumps(quick_checks), document_id),
    )
    conn.commit()


def find_card_by_group_id(conn: sqlite3.Connection, document_id: int, group_id: str):
    """Returns {"title": ..., "parts": [card, ...]} for every stored part sharing
    this group_id, or None if the group doesn't exist in this document."""
    topics = load_raw_topics(conn, document_id)
    if topics is None:
        return None
    # Groups merged into this one on display (continuation slides) count as part of
    # it, so "explain simpler" covers everything the student sees on that card.
    _, alias = pack_topics(topics)
    parts = [
        card
        for topic in topics
        for card in topic.get("cards", [])
        if card.get("group_id") == group_id or alias.get(card.get("group_id")) == group_id
    ]
    if not parts:
        return None
    # stored order is document order: the group's own parts first, then merged ones
    return {"title": parts[0]["title"], "parts": parts}


def get_cached_explain_simpler(conn: sqlite3.Connection, document_id: int, group_id: str, level: int):
    row = conn.execute(
        "SELECT explain_simpler_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    if not row:
        return None
    cache = json.loads(row["explain_simpler_json"])
    return cache.get(f"{group_id}:{level}")


def save_explain_simpler(conn: sqlite3.Connection, document_id: int, group_id: str, level: int, data: dict) -> None:
    row = conn.execute(
        "SELECT explain_simpler_json FROM document_cards WHERE document_id = ?", (document_id,)
    ).fetchone()
    cache = json.loads(row["explain_simpler_json"]) if row else {}
    cache[f"{group_id}:{level}"] = data
    conn.execute(
        "UPDATE document_cards SET explain_simpler_json = ? WHERE document_id = ?",
        (json.dumps(cache), document_id),
    )
    conn.commit()


def get_user_settings(conn: sqlite3.Connection, user_id: int) -> dict:
    row = conn.execute("SELECT ai_consent FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    return {"ai_consent": row["ai_consent"] if row else None}


def set_user_settings(conn: sqlite3.Connection, user_id: int, ai_consent: str) -> dict:
    conn.execute(
        """
        INSERT INTO user_settings (user_id, ai_consent, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id) DO UPDATE SET ai_consent = excluded.ai_consent, updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, ai_consent),
    )
    conn.commit()
    return {"ai_consent": ai_consent}
