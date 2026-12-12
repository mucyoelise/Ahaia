"""How many questions a document gets, and writing and checking them.

Every question passes two gates before a learner sees it: the filters in service.py
(valid format, not vague, the model's own "other options are clearly wrong"), and
`verify_questions`, where the AI answers it from the source card alone without being
told which option was marked. Only questions where both answers agree are kept.
"""

import json
import math
import random

from documents_store import MIN_QUESTIONS

from . import prompts, service

CARDS_PER_QUESTION = 4
MAX_QUESTIONS = 15
# Extra rounds of asking when the filters leave a document below its target.
EXTRA_ATTEMPTS = 2


def question_target(card_count: int, section_count: int) -> int:
    """One per 4 cards, at least 4, at most 15. Each section gets one where the cap
    allows, so every topic in the player keeps its quick check."""
    if card_count == 0:
        return 0
    return min(MAX_QUESTIONS, max(MIN_QUESTIONS, math.ceil(card_count / CARDS_PER_QUESTION), section_count))


def share_out(count: int, cards: dict, existing: dict) -> dict:
    """Splits `count` new questions over the sections: first one for each section that
    has none (largest first), then in proportion to their number of cards."""
    wanted = {section: 0 for section in cards}
    open_sections = [section for section, card_count in cards.items() if card_count]
    for _ in range(count if open_sections else 0):
        have = {section: existing.get(section, 0) + wanted[section] for section in open_sections}
        best = max(open_sections, key=lambda s: (have[s] == 0, cards[s] / (have[s] + 1)))
        wanted[best] += 1
    return wanted


def write_questions(provider, topic_title: str, groups: list, count: int, existing: list) -> list:
    """Asks for `count` more questions about these cards, different from `existing`."""
    cards_block = "\n\n".join(
        prompts.ENHANCE_CARD_BLOCK_TEMPLATE.format(
            index=i, title_source=g["title_source"], title=g["title"], content_text=g["text"]
        )
        for i, g in enumerate(groups)
    )
    user_prompt = prompts.QUESTIONS_USER_PROMPT_TEMPLATE.format(
        topic_title=topic_title, cards_block=cards_block,
        question_rules=prompts.question_rules(f"write exactly {count}"),
        existing="\n".join(f"- {q}" for q in existing) or "(none)",
    )
    data = _parse(provider.complete_json(prompts.QUESTIONS_SYSTEM_PROMPT, user_prompt))
    return service.validate_questions(data.get("quick_check"), groups, count)


def verify_questions(provider, questions: list, text_by_group: dict) -> list:
    """The independent check. A question without a source card can't be checked, and one
    the check doesn't answer (or answers differently) isn't trusted: both are dropped."""
    questions = [q for q in questions if text_by_group.get(q["group_id"])]
    if not questions:
        return []

    # Shuffled, so "the first option is usually right" can't make the two agree.
    orders = []
    for question in questions:
        order = list(range(len(question["options"])))
        random.Random(question["question"]).shuffle(order)
        orders.append(order)
    payload = [
        {
            "question_index": index,
            "source_text": text_by_group[question["group_id"]],
            "question": question["question"],
            "options": [question["options"][i] for i in order],
        }
        for index, (question, order) in enumerate(zip(questions, orders))
    ]
    data = _parse(provider.complete_json(
        prompts.VERIFY_SYSTEM_PROMPT, prompts.VERIFY_USER_PROMPT_PREFIX + json.dumps(payload, ensure_ascii=False)
    ))

    answers = data.get("answers")
    chosen = {
        a.get("question_index"): a.get("answer_index")
        for a in (answers if isinstance(answers, list) else [])
        if isinstance(a, dict) and isinstance(a.get("question_index"), int)
    }
    return [
        question for index, (question, order) in enumerate(zip(questions, orders))
        if chosen.get(index) == order.index(question["correct_index"]) and not isinstance(chosen.get(index), bool)
    ]


def _parse(raw) -> dict:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
