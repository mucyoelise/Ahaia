import re

from .blocks import content_block, derive_fallback_title
from .continuation import normalize_title, split_continuation

_NOISE_TITLE_RE = re.compile(
    r"^(thank you!?|thanks!?|questions\??|any questions\??|q\s*&\s*a|agenda|outline|"
    r"table of contents|contents)$",
    re.IGNORECASE,
)


def chunk_slides(extracted: dict) -> list:
    slides = _group_by_slide(extracted["blocks"])
    if not slides:
        return []

    # The opening/title slide only feeds the document title; it never becomes a card
    # (a title slide repeated as "Card 1 of N" would just waste the student's time).
    body_slides = slides[1:] if len(slides) > 1 else slides

    raw_items = []
    for slide_no, slide_blocks in body_slides:
        title, content, notes = _slide_parts(slide_blocks)

        if title and _is_noise_title(title):
            continue  # "Thank you" / "Questions?" slides carry no learning content

        if title and not content and not notes:
            raw_items.append({"kind": "section_header", "title": title.strip()})
            continue

        if not content and not notes:
            continue  # nothing left to show

        if title:
            card_title, title_source = title.strip(), "slide_title"
        else:
            card_title = derive_fallback_title(content) or f"Slide {slide_no}"
            title_source = "generated_fallback"

        raw_items.append(
            {
                "kind": "card",
                "title": card_title,
                "title_source": title_source,
                "content": content,
                "notes": notes,
                "location": _card_location(slide_blocks, slide_no),  # kept at the first slide for display
                "_last_slide": slide_no,  # used only to check consecutiveness while merging
            }
        )

    merged = _merge_continued_slides(raw_items)
    return _assign_topics(merged, extracted.get("title") or "Untitled document")


def _slide_number(location: dict):
    """PowerPoint blocks carry a slide number; a deck exported to PDF carries pages."""
    return location.get("slide", location.get("page"))


def _card_location(slide_blocks: list, slide_no: int) -> dict:
    return {"slide": slide_no} if "slide" in slide_blocks[0]["location"] else {"page": slide_no}


def _group_by_slide(blocks: list) -> list:
    slides: dict = {}
    order = []
    for block in blocks:
        slide_no = _slide_number(block["location"])
        if slide_no is None:
            continue
        if slide_no not in slides:
            slides[slide_no] = []
            order.append(slide_no)
        slides[slide_no].append(block)
    return [(no, slides[no]) for no in order]


def _slide_parts(slide_blocks: list):
    title = None
    content = []
    notes = None
    for block in slide_blocks:
        if block["type"] == "slide_title":
            title = block["text"]
        elif block["type"] == "notes":
            notes = block["text"]
        else:
            # PDF decks also yield paragraphs and extra headings, not only bullets.
            content.append(content_block(block))
    return title, content, notes


def _is_noise_title(title: str) -> bool:
    return bool(_NOISE_TITLE_RE.match(title.strip()))


def _merge_continued_slides(items: list) -> list:
    # A continuation slide ("CONT...", "Topic (cont.)", or simply the same title on
    # the next slide) is merged into the previous card, whatever the combined size.
    # Pagination (chunking/pagination.py) then decides, with its single definition
    # of "full", whether the merged content fits on one card or needs a continuation
    # part — so a continuation card only appears when the previous card is full, and
    # it always carries the previous card's title, never a bare "CONT...".
    merged: list = []
    for item in items:
        if item["kind"] != "card":
            merged.append(item)
            continue

        base_title, is_marked = split_continuation(item["title"])
        previous = merged[-1] if merged and merged[-1]["kind"] == "card" else None

        if previous is not None and _continues(previous, item, base_title, is_marked):
            previous["content"] = previous["content"] + item["content"]
            previous["_last_slide"] = item["_last_slide"]
            if item["notes"]:
                previous["notes"] = (
                    f"{previous['notes']}\n\n{item['notes']}" if previous["notes"] else item["notes"]
                )
            continue

        if is_marked:
            # Nothing to continue from: never show the marker itself as a title.
            if base_title:
                item["title"] = base_title
            else:
                item["title"] = derive_fallback_title(item["content"]) or f"Slide {_slide_number(item['location'])}"
                item["title_source"] = "generated_fallback"
        merged.append(item)
    return merged


def _continues(previous: dict, item: dict, base_title: str, is_marked: bool) -> bool:
    if is_marked and not base_title:
        return True  # bare "CONT..." always continues the card right before it
    if normalize_title(previous["title"]) != normalize_title(base_title):
        return False
    # "Topic (cont.)" is explicit; a repeated plain title only counts when the
    # slides are consecutive (the same title much later is likely a recap).
    return is_marked or previous["_last_slide"] == _slide_number(item["location"]) - 1


def _assign_topics(items: list, document_title: str) -> list:
    topics: list = []
    current_topic = None

    for item in items:
        if item["kind"] == "section_header":
            current_topic = {"title": item["title"], "cards": []}
            topics.append(current_topic)
            continue

        if current_topic is None:
            current_topic = {"title": document_title, "cards": []}
            topics.append(current_topic)

        current_topic["cards"].append(item)

    return [t for t in topics if t["cards"]]
