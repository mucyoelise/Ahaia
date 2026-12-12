"""One-off cleanup: removes the demo topics and questions that seed.py used to add.

Learners' answers to them are kept and still count in their totals (shown as "Removed
topic"). A demo topic a learner put to real use, by filing a document under it or adding
a question to it, is kept, and only its demo questions go. Safe to run again.

Run from backend/ with the server stopped:
    .venv/Scripts/python.exe scripts/remove_demo_quiz.py            # dry run, changes nothing
    .venv/Scripts/python.exe scripts/remove_demo_quiz.py --apply    # backs up the database, then cleans it

Uses DB_PATH from backend/.env like the server does; --db picks another file.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import quiz_bank  # noqa: E402
from scripts.database_script import run  # noqa: E402

DEMO_QUESTIONS = {
    "Neural Networks & Latent Space": (
        "What is the primary role of the latent space representation in an autoencoder?",
        "Which loss function is predominantly applied in Variational Autoencoders (VAEs)?",
        "What happens when latent vectors undergo spherical linear interpolation (slerp)?",
    ),
    "Quantum Tensor Systems": (
        "What does tensor contraction in Matrix Product States (MPS) represent?",
        "Why are Tensor Networks valuable in simulating high-dimensional quantum systems?",
    ),
    "Spatial Manifolds & Topology": (
        "In differential geometry, what is the intrinsic curvature of a 2D sphere?",
        "What does the Riemann curvature tensor quantify on a smooth Riemannian manifold?",
    ),
    "Cognitive Computing & Architecture": (
        "How does working memory gating function in biological and artificial neural architectures?",
    ),
}


def remove_demo_content(conn: sqlite3.Connection) -> dict:
    """All or nothing. Returns what was removed, for the log."""
    removed = {"topics": 0, "questions": 0, "attempts_kept": 0, "topics_kept": []}
    try:
        for name, texts in DEMO_QUESTIONS.items():
            row = conn.execute("SELECT id FROM topics WHERE name = ?", (name,)).fetchone()
            if row is None:
                continue
            topic_id = row[0]
            rows = conn.execute("SELECT id, text FROM questions WHERE topic_id = ?", (topic_id,)).fetchall()
            demo = [question_id for question_id, text in rows if text in texts]
            in_use = len(demo) < len(rows) or conn.execute(
                "SELECT 1 FROM documents WHERE topic_id = ?", (topic_id,)
            ).fetchone()

            removed["attempts_kept"] += quiz_bank.detach_attempts(conn, demo, removed_topic=None if in_use else name)
            quiz_bank.delete_questions(conn, demo)
            removed["questions"] += len(demo)
            if in_use:
                removed["topics_kept"].append(name)
                continue
            conn.execute("DELETE FROM user_topics WHERE topic_id = ?", (topic_id,))
            conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
            removed["topics"] += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return removed


def main(conn: sqlite3.Connection) -> bool:
    removed = remove_demo_content(conn)
    print(
        f"Removed {removed['topics']} demo topic(s) and {removed['questions']} demo question(s). "
        f"Kept {removed['attempts_kept']} past answer(s)."
    )
    for name in removed["topics_kept"]:
        print(f"Kept the topic {name!r}: a learner has documents or questions in it.")
    return True


if __name__ == "__main__":
    raise SystemExit(run(__doc__, main))
