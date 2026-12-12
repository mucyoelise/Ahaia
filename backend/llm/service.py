import json
import logging
import re
import threading

from chunking.pagination import paginate_card

from . import prompts
from .errors import LLMError

logger = logging.getLogger(__name__)

MAX_TITLE_CHARS = 120
MAX_KEY_TERMS = 3
# Explaining jargon in simple words takes real space — up to ~1.3x the original
# is expected and fine; this is about catching "padded with extra detail", not
# punishing a slightly longer but genuinely clearer explanation.
EXPLANATION_LENGTH_SLACK_RATIO = 1.3
EXPLANATION_LENGTH_SLACK_WORDS = 8
MAX_QUICK_CHECK_QUESTIONS = 3
AWKWARD_TITLE_MARKERS = ("(continued)", "(part")

# Belt-and-suspenders against "Why is X important?"-style questions where
# several options can all be partially true: reject these by pattern even if
# the model's own self-check (other_options_are_clearly_wrong) says they're fine.
_VAGUE_QUESTION_PATTERNS = (
    re.compile(r"\bwhy is\b.*\bimportant\b", re.IGNORECASE),
    re.compile(r"\bwhy are\b.*\bimportant\b", re.IGNORECASE),
    re.compile(r"\bsignificance of\b", re.IGNORECASE),
    re.compile(r"\bwhy does\b.*\bmatter\b", re.IGNORECASE),
    re.compile(r"\bwhy is\b.*\bmatter\b", re.IGNORECASE),
)


# The cards are numbered only in the prompt; a learner can't know what "Card 3" is.
_CARD_REFERENCE = re.compile(r"\bcards?\s*#?\s*\d+\b|\bcard_index\b", re.IGNORECASE)


def _looks_vague(question: str) -> bool:
    return any(pattern.search(question) for pattern in _VAGUE_QUESTION_PATTERNS)


# --- Source grounding check -------------------------------------------------
# A cheap, no-extra-API-call check that an explanation is actually *about* its
# source card: most of its content words should appear in the source. It can't
# catch a subtly wrong fact, but it does catch the worst case — a well-formed,
# confident explanation of something else (wrong card, or made-up material).
#
# Bracketed text is ignored because the prompt asks for jargon to be defined in
# parentheses ("glucose (a type of sugar)") — those definitions are *supposed*
# to use words that aren't in the source.
GROUNDING_MIN_OVERLAP = 0.5
GROUNDING_MIN_CONTENT_WORDS = 4  # too few words to judge fairly — let it through
_GROUNDING_PREFIX_CHARS = 5

_BRACKETED = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
# Apostrophes and hyphens (incl. the non-breaking U+2011 some models emit) join a word.
_WORD = re.compile(r"[^\W\d_]+(?:['’‐‑-][^\W\d_]+)*")

# Function words, plus the everyday connective words any plain-language rewrite
# leans on ("this means", "think of it like") — neither says anything about
# whether the explanation is on-topic.
_GROUNDING_STOPWORDS = frozenset(
    """
    a about above after again against all almost also always am an and any are aren around as at back be
    because been before being below between both but by can cannot could did didn do does doesn doing don
    down during each else even ever every few first for from further get gets getting give gives go goes
    going got had has hasn have haven having he her here hers herself him himself his how however i if in
    instead into is isn it its itself just keep keeps kind kinds less let like lot lots made make makes
    making many may me means mean might more most much must my myself need needs never new no nor not now
    of off often on once one only or other others our ours ourselves out over own part parts put rather
    really same say says see seen she should simply simple since so some something sometimes still such
    take takes than that the their theirs them themselves then there these they thing things think this
    those though through thus to too two under until up upon us use used uses using very want was wasn way
    ways we well were weren what when where whether which while who whom whose why will with within without
    would yet you your yours yourself yourselves basically called call calls actually
    """.split()
)


def _grounding_stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "ly", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _content_words(text: str) -> list:
    # "doesn't" → "doesn", "it's" → "it": contractions reduce to their (stop)word.
    return [
        word
        for word in (w.lower().replace("’", "'").split("'")[0] for w in _WORD.findall(text))
        if len(word) >= 3 and word not in _GROUNDING_STOPWORDS
    ]


def explanation_source_overlap(explanation: str, source_text: str):
    """Fraction of the explanation's content words (outside brackets) that also
    appear in the source, allowing for simple word-form differences ("doubles"
    vs "doubling"). Returns None when there are too few words to judge."""
    words = _content_words(_BRACKETED.sub(" ", explanation))
    if len(words) < GROUNDING_MIN_CONTENT_WORDS:
        return None

    source_words = set(_content_words(source_text))
    source_stems = {_grounding_stem(w) for w in source_words}
    source_prefixes = {w[:_GROUNDING_PREFIX_CHARS] for w in source_words if len(w) >= _GROUNDING_PREFIX_CHARS + 1}

    def in_source(word: str) -> bool:
        if word in source_words or _grounding_stem(word) in source_stems:
            return True
        return len(word) >= _GROUNDING_PREFIX_CHARS + 1 and word[:_GROUNDING_PREFIX_CHARS] in source_prefixes

    return sum(1 for w in words if in_source(w)) / len(words)


def _is_grounded(explanation: str, source_text: str) -> bool:
    overlap = explanation_source_overlap(explanation, source_text)
    return overlap is None or overlap >= GROUNDING_MIN_OVERLAP


# Running totals for this server process, included in every log line so the log
# alone shows whether this is a real problem ("3 of 412") or not.
_grounding_lock = threading.Lock()
_grounding_stats = {"checked": 0, "low_overlap": 0, "rejected": 0}


def get_grounding_stats() -> dict:
    with _grounding_lock:
        return dict(_grounding_stats)


def _record_grounding(checked: int = 0, low_overlap: int = 0, rejected: int = 0) -> dict:
    with _grounding_lock:
        _grounding_stats["checked"] += checked
        _grounding_stats["low_overlap"] += low_overlap
        _grounding_stats["rejected"] += rejected
        return dict(_grounding_stats)


def build_card_text(card: dict) -> str:
    """Flattens one card's content blocks into plain text for the LLM. Notes are
    lecturer asides, not core content, so they're excluded — consistent with
    card_word_count elsewhere in the codebase."""
    lines = []
    for block in card.get("content", []):
        block_type = block.get("type")
        if block_type == "notes":
            continue
        if block_type == "table":
            for row in block.get("rows", []):
                lines.append(" | ".join(row))
        elif block_type == "list_item":
            lines.append(f"- {block.get('text', '')}")
        else:
            text = block.get("text", "")
            if text:
                lines.append(text)
    return "\n".join(lines)


def build_card_text_from_parts(parts: list) -> str:
    return "\n".join(t for t in (build_card_text(p) for p in parts) if t)


def group_cards_by_group_id(topic: dict) -> list:
    """One entry per logical card (group_id) — every continuation part's text
    combined, in order — since enhancement happens at the logical-card level."""
    groups = {}
    order = []
    for card in topic.get("cards", []):
        group_id = card["group_id"]
        if group_id not in groups:
            groups[group_id] = {
                "group_id": group_id,
                "title": card["title"],
                "title_source": card["title_source"],
                "texts": [],
            }
            order.append(group_id)
        groups[group_id]["texts"].append(build_card_text(card))

    return [
        {
            "group_id": groups[gid]["group_id"],
            "title": groups[gid]["title"],
            "title_source": groups[gid]["title_source"],
            "text": "\n".join(t for t in groups[gid]["texts"] if t),
        }
        for gid in order
    ]


def _looks_awkward(title: str) -> bool:
    lowered = title.lower()
    return any(marker in lowered for marker in AWKWARD_TITLE_MARKERS)


def enhance_topic(provider, topic: dict, question_count: int = None) -> dict:
    """Calls the LLM once for the whole topic, validates the response, retries
    once on a bad response, and returns {"cards": {group_id: enhancement}, "quick_check": [...]}.
    `question_count` is how many questions to ask for (None: the usual 2 to 3).
    Never raises for a *content* problem — only transport/rate-limit failures
    (LLMError) propagate, so the caller can decide how to handle those."""
    groups = group_cards_by_group_id(topic)
    if not groups:
        return {"cards": {}, "quick_check": []}

    result = _request_enhancement(provider, topic["title"], groups, question_count)
    if result is None:
        result = _request_enhancement(provider, topic["title"], groups, question_count)
    if result is None:
        return {"cards": {}, "quick_check": []}

    return _apply_grounding_check(provider, topic, groups, result)


def _request_enhancement(provider, topic_title: str, groups: list, question_count: int = None):
    cards_block = "\n\n".join(
        prompts.ENHANCE_CARD_BLOCK_TEMPLATE.format(
            index=i, title_source=g["title_source"], title=g["title"], content_text=g["text"]
        )
        for i, g in enumerate(groups)
    )
    if question_count is None:
        rules = prompts.question_rules("include 2 to 3")
    elif question_count:
        rules = prompts.question_rules(f"write exactly {question_count}")
    else:
        rules = prompts.NO_QUESTIONS_RULE
    user_prompt = prompts.ENHANCE_USER_PROMPT_TEMPLATE.format(
        topic_title=topic_title, cards_block=cards_block, question_rules=rules
    )
    raw = provider.complete_json(prompts.ENHANCE_SYSTEM_PROMPT, user_prompt)
    limit = MAX_QUICK_CHECK_QUESTIONS if question_count is None else question_count
    return _parse_and_validate_enhancement(raw, groups, limit)


def _apply_grounding_check(provider, topic: dict, groups: list, result: dict) -> dict:
    """Checks every enhanced explanation against its own source card. Cards that
    fail get one retry (just those cards, in a smaller request); any that still
    fail are dropped, so the student sees the original card instead."""
    cards = result["cards"]
    low = [g for g in groups if g["group_id"] in cards and not _is_grounded(cards[g["group_id"]]["explanation"], g["text"])]
    totals = _record_grounding(checked=len(cards), low_overlap=len(low))
    if not low:
        return result

    for g in low:
        logger.warning(
            "Grounding: explanation for %r (topic %r) shares too few words with its source "
            "(overlap %.2f < %.2f) — retrying once. Process total so far: %d of %d explanations low.",
            g["title"], topic["title"], explanation_source_overlap(cards[g["group_id"]]["explanation"], g["text"]),
            GROUNDING_MIN_OVERLAP, totals["low_overlap"], totals["checked"],
        )

    retried = None
    try:
        retried = _request_enhancement(provider, topic["title"], low)
    except LLMError:
        pass  # the retry itself failed — the low-overlap cards simply fall back below

    rejected = []
    for g in low:
        replacement = (retried or {}).get("cards", {}).get(g["group_id"])
        if replacement and _is_grounded(replacement["explanation"], g["text"]):
            cards[g["group_id"]] = replacement
        else:
            del cards[g["group_id"]]
            rejected.append(g)

    if rejected:
        totals = _record_grounding(rejected=len(rejected))
        rejected_ids = {g["group_id"] for g in rejected}
        # A quick-check question written alongside an off-topic explanation is
        # just as suspect, so it goes too.
        result["quick_check"] = [q for q in result["quick_check"] if q["group_id"] not in rejected_ids]
        logger.warning(
            "Grounding: kept the original card for %s (topic %r) — explanation still off-source after retry. "
            "Process total so far: %d rejected of %d explanations checked.",
            ", ".join(repr(g["title"]) for g in rejected), topic["title"], totals["rejected"], totals["checked"],
        )

    return result


def _parse_and_validate_enhancement(raw: str, groups: list, question_limit: int = MAX_QUICK_CHECK_QUESTIONS):
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("cards"), list):
        return None

    by_index = dict(enumerate(groups))
    validated_cards = {}
    for item in data["cards"]:
        if not isinstance(item, dict):
            continue
        group = by_index.get(item.get("card_index"))
        if group is None:
            continue
        validated = _validate_card_enhancement(item, group)
        if validated:
            validated_cards[group["group_id"]] = validated

    if not validated_cards:
        return None  # the whole response was useless — caller retries once

    return {
        "cards": validated_cards,
        "quick_check": validate_questions(data.get("quick_check"), groups, question_limit),
    }


def validate_questions(items, groups: list, limit: int) -> list:
    """The questions that pass the filters, at most `limit`."""
    by_index = dict(enumerate(groups))
    questions = [_validate_quick_check_question(item, by_index) for item in (items if isinstance(items, list) else [])]
    return [question for question in questions if question][:limit]


def _validate_card_enhancement(item: dict, group: dict):
    title = item.get("title")
    explanation = item.get("explanation")
    example = item.get("example")
    key_terms = item.get("key_terms")

    if not isinstance(explanation, str) or not explanation.strip():
        return None
    explanation = explanation.strip()

    if not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE_CHARS:
        return None

    original_words = len(group["text"].split())
    explanation_words = len(explanation.split())
    if original_words > 0 and explanation_words > original_words * EXPLANATION_LENGTH_SLACK_RATIO + EXPLANATION_LENGTH_SLACK_WORDS:
        return None  # not concise enough — reject rather than show a longer "simplification"

    clean_terms = []
    if isinstance(key_terms, list):
        source_lower = group["text"].lower()
        for term_item in key_terms[:MAX_KEY_TERMS]:
            if not isinstance(term_item, dict):
                continue
            term = term_item.get("term")
            definition = term_item.get("definition")
            if not isinstance(term, str) or not isinstance(definition, str):
                continue
            if not term.strip() or not definition.strip():
                continue
            if term.strip().lower() not in source_lower:
                continue  # hallucinated term — not actually in the source
            clean_terms.append({"term": term.strip(), "definition": definition.strip()})

    if not isinstance(example, str) or not example.strip():
        example = None
    else:
        example = example.strip()

    # The title rule is enforced here, in code — not left to the model's judgment.
    keep_original = group["title_source"] != "generated_fallback" and not _looks_awkward(group["title"])
    final_title = group["title"] if keep_original else title.strip()

    parts = paginate_card([{"type": "paragraph", "text": explanation}])

    return {
        "title": final_title,
        "explanation": explanation,
        "key_terms": clean_terms,
        "example": example,
        "parts": parts,
        "total_parts": len(parts),
    }


def _validate_quick_check_question(item: dict, by_index: dict):
    if not isinstance(item, dict):
        return None

    question = item.get("question")
    options = item.get("options")
    correct_index = item.get("correct_index")
    explanation = item.get("explanation")
    card_index = item.get("card_index")
    other_options_are_clearly_wrong = item.get("other_options_are_clearly_wrong")

    if not isinstance(question, str) or not question.strip():
        return None
    if not isinstance(options, list) or not (2 <= len(options) <= 6):
        return None
    if not all(isinstance(o, str) and o.strip() for o in options):
        return None
    if not isinstance(correct_index, int) or isinstance(correct_index, bool) or not (0 <= correct_index < len(options)):
        return None
    if not isinstance(explanation, str) or not explanation.strip():
        return None
    # The model must have explicitly self-certified that every wrong option is
    # clearly false — if it's unsure (or the field is missing entirely), drop
    # the question rather than risk showing one with two defensible answers.
    if other_options_are_clearly_wrong is not True:
        return None
    # Extra safety net: reject vague "why is X important" style questions even
    # if the model's self-check claimed they were fine.
    if _looks_vague(question):
        return None
    if any(_CARD_REFERENCE.search(text) for text in (question, explanation, *options)):
        return None

    group = by_index.get(card_index) if isinstance(card_index, int) else None

    return {
        "question": question.strip(),
        "options": [o.strip() for o in options],
        "correct_index": correct_index,
        "explanation": explanation.strip(),
        "group_id": group["group_id"] if group else None,
    }


def explain_simpler(provider, card_title: str, card_text: str, level: int, previous_explanation: str = None) -> dict:
    """On-demand "explain it simpler" for one card. Level 1 is the first simpler
    pass; level 2 ("still confused?") goes even simpler and references the first
    explanation. Raises LLMError on transport failure; returns None if the
    response fails validation even after one retry (caller shows a friendly error,
    never a broken card)."""
    if level == 2:
        user_prompt = prompts.EXPLAIN_SIMPLER_USER_PROMPT_LEVEL_2.format(
            previous_explanation=previous_explanation or "", title=card_title, content_text=card_text
        )
    else:
        user_prompt = prompts.EXPLAIN_SIMPLER_USER_PROMPT_LEVEL_1.format(title=card_title, content_text=card_text)

    for _attempt in range(2):
        raw = provider.complete_json(prompts.EXPLAIN_SIMPLER_SYSTEM_PROMPT, user_prompt)
        parsed = _parse_explain_simpler(raw)
        if parsed:
            return parsed
    return None


def _parse_explain_simpler(raw: str):
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None

    simple_explanation = data.get("simple_explanation")
    analogy = data.get("analogy")
    main_idea = data.get("main_idea")

    if not isinstance(simple_explanation, str) or not simple_explanation.strip():
        return None
    if not isinstance(main_idea, str) or not main_idea.strip():
        return None
    if analogy is not None and not isinstance(analogy, str):
        analogy = None

    return {
        "simple_explanation": simple_explanation.strip(),
        "analogy": analogy.strip() if isinstance(analogy, str) and analogy.strip() else None,
        "main_idea": main_idea.strip(),
    }


__all__ = [
    "LLMError",
    "build_card_text",
    "group_cards_by_group_id",
    "enhance_topic",
    "explain_simpler",
]
