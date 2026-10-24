import re

from .blocks import content_block, derive_fallback_title

_NOISE_TITLE_RE = re.compile(
    r"^(thank you!?|thanks!?|questions\??|any questions\??|q\s*&\s*a|agenda|outline|"
    r"table of contents|contents)$",
    re.IGNORECASE,
)
_CONT_SUFFIX_RE = re.compile(r"\s*\((cont\.?|continued)\)\s*$", re.IGNORECASE)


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
                "location": {"slide": slide_no},  # kept at the first slide for display
                "_last_slide": slide_no,  # used only to check consecutiveness while merging
            }
        )

    merged = _merge_continued_slides(raw_items)
    return _assign_topics(merged, extracted.get("title") or "Untitled document")


def _group_by_slide(blocks: list) -> list:
    slides: dict = {}
    order = []
    for block in blocks:
        slide_no = block["location"].get("slide")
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
        elif block["type"] in ("list_item", "table"):
            content.append(content_block(block))
    return title, content, notes


def _is_noise_title(title: str) -> bool:
    return bool(_NOISE_TITLE_RE.match(title.strip()))


def _normalize_title(title: str) -> str:
    return _CONT_SUFFIX_RE.sub("", title).strip().lower()


def _merge_continued_slides(items: list) -> list:
    # Always merge same-titled consecutive slides, regardless of the combined size —
    # pagination (chunking/pagination.py) splits the result back into screen-sized
    # continuation parts afterward, so there's no need for a size cap here.
    merged: list = []
    for item in items:
        if (
            item["kind"] == "card"
            and merged
            and merged[-1]["kind"] == "card"
            and merged[-1]["_last_slide"] == item["location"]["slide"] - 1
            and _normalize_title(merged[-1]["title"]) == _normalize_title(item["title"])
        ):
            previous = merged[-1]
            previous["content"] = previous["content"] + item["content"]
            previous["_last_slide"] = item["location"]["slide"]
            if item["notes"]:
                previous["notes"] = (
                    f"{previous['notes']}\n\n{item['notes']}" if previous["notes"] else item["notes"]
                )
            continue
        merged.append(item)
    return merged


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
