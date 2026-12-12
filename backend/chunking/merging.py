"""Puts small neighbouring cards of a topic on one screen.

Runs on the packed, already paginated cards (chunking/packing.py), separately for the
original and the simplified text since their sizes differ. The result is only a plan:
lists of group ids to show together. Saved cards, AI text and progress all stay per
logical card, so nothing has to move when these rules change. The player builds the
merged card, with one section per logical card (src/app/store/mergedCards.ts).
"""

from .blocks import TARGET_MAX_WEIGHT, block_weight, card_weight

LIGHT_CARD_RATIO = 0.4  # only cards below this share of a full card (32 of 80) are merged
MAX_SECTIONS = 3


def merge_plan(topic: dict) -> dict:
    """{"cards": [[group_id, ...], ...], "simplified_cards": [...]} for one packed
    topic; each inner list is 2-3 consecutive cards shown as one."""
    with_table = {
        card["group_id"] for card in topic["cards"] if any(b["type"] == "table" for b in card["content"])
    }
    return {
        key: _plan(topic.get(key) or [], with_table) for key in ("cards", "simplified_cards")
    }


def section_weight(card: dict) -> int:
    """Weight of a card's displayed text, without its title. As everywhere else, the
    key terms and example under a simplified text are not counted."""
    return card_weight((card.get("enhanced") or card)["content"])


def titled_weight(card: dict) -> int:
    """Weight of a card as a section: its title is shown as a subheading."""
    title = (card.get("enhanced") or card)["title"]
    return section_weight(card) + block_weight({"type": "subheading", "text": title})


def _plan(cards: list, with_table: set) -> list:
    runs, run, run_weight = [], [], 0
    for card in cards:
        mergeable = (
            card["total_parts"] == 1
            and card["group_id"] not in with_table
            and section_weight(card) < TARGET_MAX_WEIGHT * LIGHT_CARD_RATIO
        )
        weight = titled_weight(card)
        if run and not (mergeable and len(run) < MAX_SECTIONS and run_weight + weight <= TARGET_MAX_WEIGHT):
            runs.append(run)
            run, run_weight = [], 0
        if mergeable:
            run.append(card["group_id"])
            run_weight += weight
    runs.append(run)
    return [run for run in runs if len(run) > 1]
