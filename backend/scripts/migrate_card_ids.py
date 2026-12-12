"""One-off migration: gives documents saved with position-based card ids
("card-group-9") content-based ones, moving progress, AI text, quick checks and the
resume position along. See rechunk.py. Safe to run again: migrated documents are
skipped, and documents that aren't migrated keep working with their old ids.

Run from backend/ with the server stopped:
    .venv/Scripts/python.exe scripts/migrate_card_ids.py            # dry run, changes nothing
    .venv/Scripts/python.exe scripts/migrate_card_ids.py --apply    # backs up the database, then migrates

Uses DB_PATH from backend/.env like the server does; --db picks another file.
"""

import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rechunk import DROPPED_KINDS, migrate_document_ids  # noqa: E402
from scripts.database_script import run  # noqa: E402


def migrate(conn: sqlite3.Connection) -> bool:
    totals = Counter()
    for (document_id,) in conn.execute("SELECT document_id FROM document_cards ORDER BY document_id").fetchall():
        try:
            stats = migrate_document_ids(conn, document_id)
        except Exception as error:  # this document is rolled back; carry on with the rest
            totals["failed"] += 1
            print(f"document {document_id}: FAILED, left unchanged ({type(error).__name__}: {error})")
            continue
        if stats is None:
            totals["skipped"] += 1
            print(f"document {document_id}: nothing to do")
            continue
        totals["migrated"] += 1
        totals.update(stats["dropped"])
        dropped = ", ".join(f"{n} {kind}" for kind, n in stats["dropped"].items() if n) or "nothing"
        print(f"document {document_id}: {stats['matched']} cards kept, dropped {dropped}")
    print(
        f"{totals['migrated']} migrated, {totals['skipped']} skipped, {totals['failed']} failed. Dropped in total: "
        + ", ".join(f"{totals[kind]} {kind}" for kind in DROPPED_KINDS)
    )
    return not totals["failed"]


if __name__ == "__main__":
    raise SystemExit(run(__doc__, migrate))
