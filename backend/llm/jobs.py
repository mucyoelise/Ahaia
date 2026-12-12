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

import logging
import sqlite3
import threading
import time

import documents_store as docstore

from . import questions as question_writer
from . import service
from .errors import LLMError, RateLimitExhaustedError
from .provider import get_provider

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_jobs = {}  # document_id -> {"status": ..., "total_topics": ..., "completed_topics": ...}

# A sustained free-tier rate limit (every model in the fallback chain exhausted)
# usually clears within its own per-minute window. Rather than give up on a
# topic the first time this happens, wait and try that same topic again a
# couple more times before falling back to its original, un-enhanced cards —
# this is the "job resumes automatically" behavior, no student action needed.
TOPIC_RETRY_ATTEMPTS = 3
TOPIC_RETRY_BACKOFF_SECONDS = 20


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

    if not _claim(document_id):
        return "already_running"
    thread = threading.Thread(target=_run_job, args=(document_id, db_path, provider), daemon=True)
    thread.start()
    return "running"


def start_enhancement_jobs(document_ids: list, db_path: str) -> bool:
    """The same for several documents, one after the other in a single thread so the
    provider's free-tier limits hold. False when no provider is configured."""
    provider = get_provider()
    if provider is None or not document_ids:
        return False

    def run_all():
        for document_id in document_ids:
            if _claim(document_id):
                try:
                    _run_job(document_id, db_path, provider)
                except Exception:
                    logger.exception("Enhancement of document %s failed", document_id)
                    _set_job(document_id, status="failed")

    threading.Thread(target=run_all, daemon=True).start()
    return True


def _claim(document_id: int) -> bool:
    with _lock:
        existing = _jobs.get(document_id)
        if existing and existing["status"] in ("running", "rate_limited"):
            return False
        _jobs[document_id] = {"status": "running", "total_topics": 0, "completed_topics": 0}
        return True


def _run_job(document_id: int, db_path: str, provider) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        topics = docstore.load_raw_topics(conn, document_id)
        if topics is None:
            _set_job(document_id, status="failed")
            return

        _set_job(document_id, total_topics=len(topics))
        cards_per_section, target = _question_plan(topics)
        state = docstore.load_question_state(conn, document_id)
        # "done" = every attempt was made for this target, even if it fell short: a
        # short document isn't sent to the AI again each time it is opened.
        questions_done = state.get("done") and state.get("target") == target
        visible = docstore.count_visible_questions(conn, document_id)
        missing = 0 if questions_done else max(0, target - sum(visible.values()))
        wanted = question_writer.share_out(missing, cards_per_section, visible)
        complete = True

        for index, topic in enumerate(topics):
            if docstore.has_withdrawn_consent(conn, document_id):
                complete = False
                break
            try:
                _enhance_section(conn, document_id, provider, topic, wanted[topic["id"]], target)
            except Exception as error:
                # This topic stays un-enhanced (its original cards are the fallback);
                # one topic's failure must never crash the whole job.
                complete = False
                conn.rollback()
                if not isinstance(error, LLMError):
                    logger.exception("Enhancing topic %r of document %s failed", topic.get("title"), document_id)

            # Always back to "running" here: a topic that just finished retrying
            # through a rate limit must not leave the job stuck on "rate_limited"
            # once it's moved on, whether that topic succeeded or gave up.
            _set_job(document_id, status="running", completed_topics=index + 1)

        if missing:
            complete = _top_up_questions(conn, document_id, provider, topics, target) and complete
            docstore.save_question_state(conn, document_id, {"target": target, "done": complete})

        _set_job(document_id, status="done")
    finally:
        conn.close()


def _question_plan(topics: list):
    """({section id: number of cards}, how many questions the document should have)."""
    cards_per_section = {t["id"]: len(service.group_cards_by_group_id(t)) for t in topics}
    return cards_per_section, question_writer.question_target(sum(cards_per_section.values()), len(cards_per_section))


def _enhance_section(conn, document_id: int, provider, topic: dict, question_count: int, target: int) -> None:
    """Simplifies the cards that have no AI text yet and writes the section's share of
    questions. When every card is new, one request does both."""
    enhancement, _ = docstore.load_enhancement_state(conn, document_id)
    cards = topic.get("cards", [])
    todo = [card for card in cards if card["group_id"] not in enhancement]
    candidates = []
    if todo:
        ask_now = question_count if len(todo) == len(cards) else 0
        result = _enhance_topic_with_retries(document_id, provider, {**topic, "cards": todo}, ask_now)
        docstore.add_enhancement(conn, document_id, topic["id"], result["cards"])
        candidates = result["quick_check"]
        question_count -= ask_now
    if question_count:
        candidates = _write_questions(conn, document_id, provider, topic, question_count)
    _keep_verified(conn, document_id, provider, topic, candidates, target)


def _top_up_questions(conn, document_id: int, provider, topics: list, target: int) -> bool:
    """Asks again for what the filters and the answer check removed. Returns False if
    the AI couldn't be reached, so the next job tries again."""
    complete = True
    for _ in range(question_writer.EXTRA_ATTEMPTS):
        visible = docstore.count_visible_questions(conn, document_id)
        missing = target - sum(visible.values())
        if missing <= 0:
            break
        usable = {t["id"]: len(_question_sources(conn, document_id, t)) for t in topics}
        wanted = question_writer.share_out(missing, usable, visible)
        for topic in topics:
            if not wanted[topic["id"]]:
                continue
            if docstore.has_withdrawn_consent(conn, document_id):
                return False
            try:
                candidates = _write_questions(conn, document_id, provider, topic, wanted[topic["id"]])
                _keep_verified(conn, document_id, provider, topic, candidates, target)
            except LLMError:
                complete = False
            _set_job(document_id, status="running")
    return complete


def _question_sources(conn, document_id: int, topic: dict) -> list:
    """The cards questions may be about: a card whose AI explanation was rejected (or
    never came) has none stored, and is left out."""
    enhancement, _ = docstore.load_enhancement_state(conn, document_id)
    return [g for g in service.group_cards_by_group_id(topic) if g["group_id"] in enhancement and g["text"].strip()]


def _write_questions(conn, document_id: int, provider, topic: dict, count: int) -> list:
    sources = _question_sources(conn, document_id, topic)
    if not sources:
        return []
    _, quick_checks = docstore.load_enhancement_state(conn, document_id)
    existing = [q["question"] for q in quick_checks.get(topic["id"]) or []]
    return _with_rate_limit_retries(
        document_id,
        lambda: question_writer.write_questions(provider, topic["title"], sources, count, existing),
    )


def _keep_verified(conn, document_id: int, provider, topic: dict, candidates: list, target: int) -> None:
    """Stores the questions whose independent answer agrees with the marked one."""
    if not candidates:
        return
    text_by_group = {g["group_id"]: g["text"] for g in service.group_cards_by_group_id(topic)}
    agreed = _with_rate_limit_retries(
        document_id, lambda: question_writer.verify_questions(provider, candidates, text_by_group)
    )
    if len(agreed) < len(candidates):
        logger.info(
            "Document %s: dropped %d of %d question(s) after the answer check",
            document_id, len(candidates) - len(agreed), len(candidates),
        )
    docstore.append_quick_check_questions(conn, document_id, topic["id"], agreed, target)


def _enhance_topic_with_retries(document_id: int, provider, topic: dict, question_count: int = None) -> dict:
    return _with_rate_limit_retries(document_id, lambda: service.enhance_topic(provider, topic, question_count))


def _with_rate_limit_retries(document_id: int, call):
    """Runs one AI request, and if every model in the provider's own
    fallback chain is still rate-limited, waits out the free-tier per-minute
    window and tries the same request again (a few times) before giving up.
    While waiting, the job status flips to "rate_limited" so the frontend can
    show a calm "AI is busy" message instead of looking stalled."""
    for attempt in range(TOPIC_RETRY_ATTEMPTS):
        try:
            result = call()
            if attempt > 0:
                _set_job(document_id, status="running")
            return result
        except RateLimitExhaustedError:
            if attempt == TOPIC_RETRY_ATTEMPTS - 1:
                raise
            _set_job(document_id, status="rate_limited")
            time.sleep(TOPIC_RETRY_BACKOFF_SECONDS)


def explain_simpler_for_text(title: str, text: str, level: int, previous_explanation: str = None):
    """Same as request_explain_simpler, but for a card that isn't saved anywhere
    (a logged-out student's session) — the card text comes from the request, and
    nothing is cached. Returns (result, error_code); exactly one is None."""
    provider = get_provider()
    if provider is None:
        return None, "ai_disabled"
    try:
        result = service.explain_simpler(provider, title, text, level, previous_explanation)
    except LLMError:
        return None, "ai_unavailable"
    if result is None:
        return None, "ai_unavailable"
    return result, None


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


def regenerate_quick_check(db_path: str, document_id: int, topic_id: str, provider=None) -> bool:
    """After a learner reports a quick-check question, ask the AI for this topic
    again in the background and keep only new questions as replacements. Returns
    False (and does nothing) when no AI provider is configured."""
    provider = provider or get_provider()
    if provider is None:
        return False
    threading.Thread(
        target=_run_regeneration, args=(db_path, document_id, topic_id, provider), daemon=True
    ).start()
    return True


def _run_regeneration(db_path: str, document_id: int, topic_id: str, provider) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        topics = docstore.load_raw_topics(conn, document_id) or []
        topic = next((t for t in topics if t.get("id") == topic_id), None)
        if topic is None:
            return
        _, target = _question_plan(topics)
        missing = target - sum(docstore.count_visible_questions(conn, document_id).values())
        if missing > 0:
            candidates = _write_questions(conn, document_id, provider, topic, missing)
            _keep_verified(conn, document_id, provider, topic, candidates, target)
    except Exception:
        # A replacement is a nice-to-have; the reported question is already hidden.
        logger.warning("No replacement question for document %s", document_id, exc_info=True)
    finally:
        conn.close()
