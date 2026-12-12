"""Packs a document's cards for display — as few cards as possible, each as full as
it can be, with no duplicated text.

Runs every time a saved document is read (documents_store.get_document_detail), so
documents saved before a chunking improvement are re-packed on display without
rewriting what is stored, and the same rules apply to old and new documents alike.

Per topic:
1. Stored cards are regrouped by group_id (one group = one logical card, whatever
   number of parts it was originally split into).
2. A group that continues the previous one ("CONT...", "Topic (cont.)", or simply the
   same title again) is merged into it. Merged-away group ids are reported in
   `alias`, so progress, quick checks and the resume position follow the merge.
3. Each group is paginated twice with the same capacity measure (paginate_card):
   once from the original text (`cards`) and once from the text actually shown when
   AI simplification is on (`simplified_cards`). Simplified text is usually much
   shorter, so it gets its own, usually smaller, number of parts — never the
   original's part count with the same paragraph repeated on every part.
4. Safety net: two consecutive cards with identical body text are collapsed into one.
"""

import re

from .blocks import card_word_count, derive_fallback_title
from .continuation import normalize_title, split_continuation
from .pagination import paginate_card
from .text_utils import estimate_read_seconds

MAX_KEY_TERMS = 8


def pack_topics(topics: list, enhancement: dict = None):
    """Returns (packed_topics, alias). Each packed topic has `cards` (original text)
    and `simplified_cards` (what simplified mode shows, or None when no card in the
    topic has AI text). `alias` maps merged-away group ids to their new group id."""
    enhancement = enhancement or {}
    alias: dict = {}
    packed = []

    for topic in topics:
        groups = _merge_continuations(_collect_groups(topic), alias, enhancement)

        cards, simplified, has_simplified = [], [], False
        for group in groups:
            original_cards = _build_cards(topic, group, paginate_card(group["content"]), None, group["card_ids"])
            cards.extend(original_cards)

            enhanced = _merged_enhancement(group, enhancement)
            if enhanced:
                has_simplified = True
                parts = paginate_card(enhanced["blocks"])
                simplified.extend(_build_cards(topic, group, parts, enhanced, []))
            else:
                # copies: each list is renumbered on its own
                simplified.extend(dict(card) for card in original_cards)

        new_topic = {key: value for key, value in topic.items() if key != "cards"}
        new_topic["cards"] = renumber_parts(drop_identical_neighbours(cards))
        new_topic["simplified_cards"] = renumber_parts(drop_identical_neighbours(simplified)) if has_simplified else None
        packed.append(new_topic)

    return packed, alias


def drop_identical_neighbours(cards: list) -> list:
    """Collapses a card whose body text is identical to the card right before it."""
    result: list = []
    previous_body = None
    for card in cards:
        body = _body_text(card.get("content", []))
        if body and body == previous_body:
            continue
        result.append(card)
        previous_body = body
    return result


def renumber_parts(cards: list) -> list:
    """Recomputes part_number/total_parts (and `order`) after cards were dropped, so
    "Part X of Y" always reflects the real number of parts."""
    totals: dict = {}
    for card in cards:
        totals[card["group_id"]] = totals.get(card["group_id"], 0) + 1
    seen: dict = {}
    for order, card in enumerate(cards, start=1):
        group_id = card["group_id"]
        seen[group_id] = seen.get(group_id, 0) + 1
        card["part_number"] = seen[group_id]
        card["total_parts"] = totals[group_id]
        card["order"] = order
        if card.get("enhanced"):
            card["enhanced"]["part_number"] = card["part_number"]
            card["enhanced"]["total_parts"] = card["total_parts"]
    return cards


def _body_text(content: list) -> str:
    pieces = []
    for block in content:
        if block.get("type") == "notes":
            continue
        if block.get("type") == "table":
            pieces.extend(cell for row in block.get("rows", []) for cell in row)
        else:
            pieces.append(block.get("text", ""))
    return re.sub(r"\s+", " ", " ".join(pieces)).strip().lower()


def _collect_groups(topic: dict) -> list:
    groups: list = []
    by_id: dict = {}
    for card in topic.get("cards", []):
        group_id = card.get("group_id") or card.get("id")
        group = by_id.get(group_id)
        if group is None:
            group = {
                "group_id": group_id,
                "title": card.get("title") or topic.get("title") or "",
                "title_source": card.get("title_source", "generated_fallback"),
                "source": card.get("source") or {},
                "members": [{"group_id": group_id, "content": []}],
                "content": [],
                "notes": [],
                "card_ids": [],
            }
            by_id[group_id] = group
            groups.append(group)
        body = [b for b in card.get("content", []) if b.get("type") != "notes"]
        group["content"].extend(body)
        group["members"][0]["content"].extend(body)
        group["notes"].extend(b for b in card.get("content", []) if b.get("type") == "notes")
        group["card_ids"].append(card.get("id"))
    return groups


def _continues(previous: dict, group: dict) -> bool:
    base, is_marked = split_continuation(group["title"])
    if is_marked:
        return not base or normalize_title(base) == normalize_title(previous["title"])
    if group["title_source"] == "generated_fallback":
        return False  # derived titles can coincide by accident
    return bool(group["title"]) and normalize_title(group["title"]) == normalize_title(previous["title"])


def _merge_continuations(groups: list, alias: dict, enhancement: dict) -> list:
    merged: list = []
    for group in groups:
        previous = merged[-1] if merged else None
        if previous is not None and _continues(previous, group):
            previous["content"].extend(group["content"])
            previous["notes"].extend(group["notes"])
            previous["members"].extend(group["members"])
            alias[group["group_id"]] = previous["group_id"]
            continue

        base, is_marked = split_continuation(group["title"])
        if is_marked:
            # Nothing to continue from: never show the marker itself as a title.
            enhanced_title = (enhancement.get(group["group_id"]) or {}).get("title")
            if base:
                group["title"] = base
            elif enhanced_title and not split_continuation(enhanced_title)[1]:
                group["title"] = enhanced_title
            else:
                group["title"] = derive_fallback_title(group["content"]) or "Continued"
                group["title_source"] = "generated_fallback"
        merged.append(group)
    return merged


def _explanation_blocks(enhanced: dict) -> list:
    explanation = enhanced.get("explanation")
    if isinstance(explanation, str) and explanation.strip():
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", explanation) if p.strip()]
        return [{"type": "paragraph", "text": p} for p in paragraphs]
    # Older stored enhancements: rebuild from the stored parts, dropping repeats.
    blocks, seen = [], set()
    for part in enhanced.get("parts") or []:
        for block in part:
            key = _body_text([block])
            if key and key not in seen:
                seen.add(key)
                blocks.append(block)
    return blocks


def merged_explanation(enhanced_cards: list, title: str):
    """One stored AI text for a card made of several saved cards, or None when any of
    them has no AI text (it would then describe only part of the card)."""
    if not enhanced_cards or not all(enhanced_cards):
        return None
    result = dict(enhanced_cards[0])
    if len(enhanced_cards) > 1:
        texts = [b["text"] for e in enhanced_cards for b in _explanation_blocks(e) if b.get("text")]
        result["explanation"] = "\n\n".join(texts)
        result["parts"] = paginate_card([{"type": "paragraph", "text": text} for text in texts])
        result["total_parts"] = len(result["parts"])
        result["key_terms"] = [t for e in enhanced_cards for t in e.get("key_terms") or []][:MAX_KEY_TERMS]
        result["example"] = next((e["example"] for e in enhanced_cards if e.get("example")), None)
    if not result.get("title") or split_continuation(result["title"])[1]:
        result["title"] = title
    return result


def _merged_enhancement(group: dict, enhancement: dict):
    """The simplified text of a (possibly merged) group. A member without AI text
    contributes its original content, so nothing is lost in simplified mode."""
    found = [enhancement.get(m["group_id"]) for m in group["members"]]
    if not any(found):
        return None

    blocks, key_terms, seen_terms, example, title = [], [], set(), None, None
    for member, enhanced in zip(group["members"], found):
        if not enhanced:
            blocks.extend(member["content"])
            continue
        blocks.extend(_explanation_blocks(enhanced))
        for term in enhanced.get("key_terms") or []:
            key = str(term.get("term", "")).strip().lower()
            if key and key not in seen_terms and len(key_terms) < MAX_KEY_TERMS:
                seen_terms.add(key)
                key_terms.append(term)
        example = example or enhanced.get("example")
        title = title or enhanced.get("title")

    if not title or split_continuation(title)[1]:
        title = group["title"]  # never "CONT..." — use the original card's title
    return {"title": title, "blocks": blocks, "key_terms": key_terms, "example": example}


def _build_cards(topic: dict, group: dict, parts: list, enhanced, original_ids: list) -> list:
    parts = [p for p in parts if p] or [[]]
    total = len(parts)
    suffix = "s" if enhanced else "p"
    cards = []
    for index, part in enumerate(parts, start=1):
        card_id = original_ids[index - 1] if index - 1 < len(original_ids) and original_ids[index - 1] else None
        content = list(part)
        if index == total and group["notes"]:
            content = content + group["notes"]
        word_count = card_word_count(part)
        card = {
            "id": card_id or f"{group['group_id']}-{suffix}{index}",
            "topic_id": topic.get("id"),
            "title": group["title"],
            "order": 0,
            "content": content,
            "source": group["source"],
            "word_count": word_count,
            "estimated_read_seconds": estimate_read_seconds(word_count),
            "title_source": group["title_source"],
            "part_number": index,
            "total_parts": total,
            "group_id": group["group_id"],
            "enhanced": None,
        }
        if enhanced:
            card["enhanced"] = {
                "title": enhanced["title"],
                "content": list(part),
                "key_terms": enhanced["key_terms"],
                "example": enhanced["example"],
                "part_number": index,
                "total_parts": total,
            }
        cards.append(card)
    return cards
