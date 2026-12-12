"""What the one-off database scripts share: a dry run on a copy by default, and a backup
before anything is changed with --apply."""

import argparse
import os
import sqlite3
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

import documents_store
import learner_topics
import quiz_bank

BACKEND_DIR = Path(__file__).resolve().parent.parent


def run(description: str, change) -> int:
    """`change(connection)` does the work and returns whether all of it succeeded."""
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="change the database (default: dry run on a copy)")
    parser.add_argument("--db", help="database file (default: DB_PATH from .env, or quiz_app.db)")
    args = parser.parse_args()

    load_dotenv(BACKEND_DIR / ".env")
    db_path = BACKEND_DIR / (args.db or os.environ.get("DB_PATH") or "quiz_app.db")
    if not db_path.is_file():
        print(f"No database at {db_path}")
        return 1

    if args.apply:
        # ".db" last, next to the original; *.backup.db is git-ignored.
        backup = db_path.with_name(f"{db_path.stem}-{time.strftime('%Y%m%d-%H%M%S')}.backup.db")
        _copy_database(db_path, backup)
        print(f"Backup: {backup}")
        ok = _run_on(db_path, change)
    else:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "dry-run.db"
            _copy_database(db_path, copy)
            ok = _run_on(copy, change)
        print("Dry run: nothing was changed. Add --apply to change the database.")
    return 0 if ok else 1


def _run_on(path: Path, change) -> bool:
    conn = sqlite3.connect(path)
    try:
        # The same additive steps as a server start, in case this database predates them.
        documents_store.init_documents_tables(conn)
        learner_topics.init_learner_topic_tables(conn, documents_store._ensure_column)
        quiz_bank.init_quiz_bank(conn, documents_store._ensure_column)
        return change(conn)
    finally:
        conn.close()


def _copy_database(source: Path, target: Path) -> None:
    with_source, with_target = sqlite3.connect(source), sqlite3.connect(target)
    with_source.backup(with_target)
    with_source.close()
    with_target.close()
