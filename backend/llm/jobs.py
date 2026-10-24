"""Background enhancement jobs and the on-demand "explain it simpler" call.

Enhancement runs topic-by-topic in a plain background thread — this app is a
single Flask process with no task queue infrastructure, and one thread per
in-flight document is plenty at this scale. Processing topics one at a time
(never in parallel) is also what keeps our own outgoing request rate sane
against the provider's free-tier limits — a simple, effective queue of one.

Job status lives in memory only (not the database): if the server restarts
mid-job, the job is lost, but any topics it already finished are safely saved
in document_cards (committed after every topic), so nothing already done is
ever lost — only the "in progress" status resets to not_started.
"""

import sqlite3
import threading

import documents_store as docstore

from . import service
from .errors import LLMError
from .provider import get_provider

_lock = threading.Lock()
_jobs = {}  # document_id -> {"status": ..., "total_topics": ..., "completed_topics": ...}


def get_job_status(document_id: int) -> dict:
    with _lock:
        job = _jobs.get(document_id)
        return dict(job) if job else {"status": "not_started", "total_topics": 0, "completed_topics": 0}


def _set_job(document_id: int, **fields) -> None:
    with _lock:
        job = _jobs.setdefault(document_id, {"status": "running", "total_topics": 0, "completed_topics": 0})
        job.update(fields)


def start_enhancement_job(document_id: int, db_path: str) -> str:
    """Kicks off background enhancement. Returns the resulting status word
    immediately: "disabled" (no provider configured), "running" (just started),
    or "already_running" (a job for this document is already in flight)."""
    provider = get_provider()
    if provider is None:
        _set_job(document_id, status="disabled", total_topics=0, completed_topics=0)
        return "disabled"

    with _lock:
        existing = _jobs.get(document_id)
        if existing and existing["status"] == "running":
            return "already_running"
        _jobs[document_id] = {"status": "running", "total_topics": 0, "completed_topics": 0}

    thread = threading.Thread(target=_run_job, args=(document_id, db_path, provider), daemon=True)
    thread.start()
    return "running"


def _run_job(document_id: int, db_path: str, provider) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        topics = docstore.load_raw_topics(conn, document_id)
        if topics is None:
            _set_job(document_id, status="failed")
            return

        _set_job(document_id, total_topics=len(topics))
        enhancement, quick_checks = docstore.load_enhancement_state(conn, document_id)

        for index, topic in enumerate(topics):
            group_ids = {card["group_id"] for card in topic.get("cards", [])}
            already_done = bool(group_ids) and group_ids.issubset(enhancement.keys()) and topic["id"] in quick_checks

            if not already_done:
                try:
                    result = service.enhance_topic(provider, topic)
                    enhancement.update(result["cards"])
                    quick_checks[topic["id"]] = result["quick_check"]
                    docstore.save_enhancement_state(conn, document_id, enhancement, quick_checks)
                except LLMError:
                    pass  # this topic stays un-enhanced; its original cards are the fallback
                except Exception:
                    pass  # one topic's unexpected failure must never crash the whole job

            _set_job(document_id, completed_topics=index + 1)

        _set_job(document_id, status="done")
    finally:
        conn.close()


def request_explain_simpler(db_path: str, document_id: int, group_id: str, level: int):
    """On-demand, synchronous — a single small card, not a batch, so no
    background thread needed. Returns (result, error_code); exactly one is None."""
    provider = get_provider()
    if provider is None:
        return None, "ai_disabled"

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        cached = docstore.get_cached_explain_simpler(conn, document_id, group_id, level)
        if cached:
            return cached, None

        card_info = docstore.find_card_by_group_id(conn, document_id, group_id)
        if card_info is None:
            return None, "not_found"

        previous_text = None
        if level == 2:
            previous = docstore.get_cached_explain_simpler(conn, document_id, group_id, 1)
            previous_text = previous["simple_explanation"] if previous else None

        card_text = service.build_card_text_from_parts(card_info["parts"])

        try:
            result = service.explain_simpler(provider, card_info["title"], card_text, level, previous_text)
        except LLMError:
            return None, "ai_unavailable"

        if result is None:
            return None, "ai_unavailable"

        docstore.save_explain_simpler(conn, document_id, group_id, level, result)
        return result, None
    finally:
        conn.close()
