from .blocks import TARGET_MIN_WEIGHT, card_weight, content_block, is_noise_block
from .continuation import normalize_title, split_continuation


def chunk_document_blocks(extracted: dict) -> list:
    blocks = [b for b in extracted["blocks"] if not is_noise_block(b)]
    heading_levels = sorted({b["level"] for b in blocks if b["type"] == "heading"})

    if not heading_levels:
        topic_title = extracted.get("title") or "Untitled document"
        raw_topics = [{"title": topic_title, "sections": [_lazy_section(blocks)]}]
    else:
        topic_level = heading_levels[0]
        card_level = heading_levels[1] if len(heading_levels) > 1 else topic_level
        raw_topics = _group_by_heading(blocks, topic_level, card_level)

    topics = []
    for raw_topic in raw_topics:
        sections = [s for s in raw_topic["sections"] if s["content"]]
        sections = _merge_undersized(sections)
        if sections:
            topics.append({"title": raw_topic["title"], "cards": sections})

    return topics


def _lazy_section(blocks: list) -> dict:
    return {
        "title": None,
        "title_source": "generated_fallback",
        "content": [content_block(b) for b in blocks if b["type"] != "heading"],
        "location": _first_location(blocks),
    }


def _first_location(blocks: list):
    for block in blocks:
        if block.get("location"):
            return dict(block["location"])
    return {}


def _group_by_heading(blocks: list, topic_level: int, card_level: int) -> list:
    topics: list = []
    current_topic = None
    current_section = None

    def start_topic(title: str):
        nonlocal current_topic, current_section
        current_topic = {"title": title, "sections": []}
        topics.append(current_topic)
        current_section = None

    def start_section(title, title_source: str, location: dict):
        nonlocal current_section
        current_section = {"title": title, "title_source": title_source, "content": [], "location": dict(location)}
        current_topic["sections"].append(current_section)

    def continues(heading_text: str, current) -> tuple:
        # "CONT...", "Topic (cont.)" etc. continue the current topic/section rather
        # than opening a new one; returns (continues_current, title_without_marker).
        base, is_marked = split_continuation(heading_text)
        if not is_marked:
            return False, heading_text
        if current is not None and (
            not base or (current["title"] and normalize_title(current["title"]) == normalize_title(base))
        ):
            return True, base
        return False, base or None

    for block in blocks:
        if block["type"] == "heading":
            if block["level"] <= topic_level:
                keep, title = continues(block["text"], current_topic)
                if not keep:
                    start_topic(title or "Untitled document")
                continue
            if block["level"] <= card_level:
                if current_topic is None:
                    start_topic("Untitled document")
                keep, title = continues(block["text"], current_section)
                if not keep:
                    source = "heading" if title else "generated_fallback"
                    start_section(title, source, block["location"])
                continue
            # A heading deeper than our two structural tiers is folded into the
            # current card as a plain paragraph line, not a new boundary — the
            # schema only models two levels (topic, card).
            block = {"type": "paragraph", "text": block["text"], "location": block["location"]}

        if current_topic is None:
            start_topic("Untitled document")
        if current_section is None:
            start_section(None, "generated_fallback", block.get("location") or {})

        current_section["content"].append(content_block(block))

    return topics


def _merge_undersized(sections: list) -> list:
    # A too-short section folds its content FORWARD into the next section, which keeps
    # its own (usually real-heading-derived) title — the opposite direction loses the
    # better title. A trailing short section with nothing after it is left as-is.
    # Oversized results are not a concern here: pagination (chunking/pagination.py)
    # splits any card — merged or not — back into screen-sized continuation parts.
    merged: list = []
    carry: list = []

    for index, section in enumerate(sections):
        content = carry + section["content"]
        carry = []
        is_last = index == len(sections) - 1

        if not is_last and card_weight(content) < TARGET_MIN_WEIGHT:
            carry = content
            continue

        new_section = dict(section)
        new_section["content"] = content
        merged.append(new_section)

    return merged
