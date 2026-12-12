"""Seeds a fresh database with the demo accounts.

The database itself is created automatically the first time the backend starts
(app.py's init_db), so this is only needed for a couple of logins to try the app.
There is no demo quiz content: quiz questions come from learners' own uploads and the
Create Quiz page. Topics listed in seed_data.json (none by default) are added too.

Usage (from the backend/ folder):
    .venv/Scripts/python.exe seed.py                    # Windows
    .venv/bin/python seed.py                            # macOS/Linux

Safe to run more than once: existing topics, questions and accounts are left
alone, so it never duplicates content or resets anyone's password.

Demo password: DEMO_PASSWORD from backend/.env if set, otherwise the local-dev
default below. These accounts are for local development only.
"""

import json
import os
import sqlite3
from pathlib import Path

from werkzeug.security import generate_password_hash

# Importing app loads backend/.env, resolves DB_PATH, and runs init_db(), so the
# seed always targets exactly the database the server will use.
import app

SEED_FILE = Path(__file__).resolve().parent / "seed_data.json"
DEMO_ACCOUNTS = ["ada@computing.edu", "learner@ahaia.test"]
DEFAULT_DEMO_PASSWORD = "ahaia-demo-2026"


def seed_quiz_content(conn: sqlite3.Connection, topics: list) -> tuple:
    added_topics = added_questions = 0
    for topic in topics:
        row = conn.execute("SELECT id FROM topics WHERE name = ?", (topic["name"],)).fetchone()
        if row:
            topic_id = row[0]
        else:
            topic_id = conn.execute("INSERT INTO topics (name) VALUES (?)", (topic["name"],)).lastrowid
            added_topics += 1

        for question in topic["questions"]:
            exists = conn.execute(
                "SELECT 1 FROM questions WHERE text = ? AND topic_id = ?", (question["text"], topic_id)
            ).fetchone()
            if exists:
                continue
            question_id = conn.execute(
                "INSERT INTO questions (text, topic_id, image_path, lecture_reference) VALUES (?, ?, ?, ?)",
                (question["text"], topic_id, question.get("image_path"), question.get("lecture_reference")),
            ).lastrowid
            for option in question["options"]:
                conn.execute(
                    "INSERT INTO options (question_id, text, is_correct, explanation) VALUES (?, ?, ?, ?)",
                    (question_id, option["text"], option["is_correct"], option.get("explanation")),
                )
            added_questions += 1
    return added_topics, added_questions


def seed_demo_accounts(conn: sqlite3.Connection, password: str) -> list:
    added = []
    for email in DEMO_ACCOUNTS:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            continue
        conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (?, ?)", (email, generate_password_hash(password))
        )
        added.append(email)
    return added


def main() -> None:
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    password = os.environ.get("DEMO_PASSWORD") or DEFAULT_DEMO_PASSWORD

    conn = sqlite3.connect(app.DB_PATH)
    try:
        added_topics, added_questions = seed_quiz_content(conn, data["topics"])
        added_accounts = seed_demo_accounts(conn, password)
        conn.commit()
    finally:
        conn.close()

    print(f"Database: {app.DB_PATH}")
    print(f"Added {added_topics} topic(s) and {added_questions} question(s).")
    if added_accounts:
        print(f"Added demo account(s): {', '.join(added_accounts)} (password: DEMO_PASSWORD or the default in seed.py)")
    else:
        print("Demo accounts already exist - left unchanged.")


if __name__ == "__main__":
    main()
