"""Stable ids for topics and logical cards, derived from content, not position.

A card's id is a short hash of its title and the start of its original text, so
re-chunking the same material gives the same ids, and adding or removing a slide
leaves every other card's id alone.

Deliberately NOT part of the hash: the file's hash and the slide/page number. Both
change for every card as soon as one slide is inserted. Ids only need to be unique
inside one document, because everything stored against them is keyed by document too.

Cards with the same title and text in one document get "-2", "-3"... in order.
"""

import hashlib
import re

from .continuation import normalize_title

BODY_CHARS = 200
_STABLE_ID_RE = re.compile(r"^[ct]-[0-9a-f]{12}(-\d+)?$")


def is_stable_id(value) -> bool:
    return isinstance(value, str) and bool(_STABLE_ID_RE.match(value))


def has_stable_ids(topics: list) -> bool:
    """True when every topic and card in a chunked document uses content-based ids."""
    return bool(topics) and all(
        is_stable_id(topic.get("id")) and all(is_stable_id(card.get("group_id")) for card in topic.get("cards", []))
        for topic in topics
    )


def card_fingerprint(title, title_source, content_blocks: list) -> str:
    # A generated title is only a copy of the text (or "Slide 7", a position).
    body = _original_text(content_blocks)
    title_key = "" if title_source == "generated_fallback" else _normalize(normalize_title(title))
    if not title_key and not body:
        body = _normalize(title)  # a one-line untitled slide: its only text became the title
    return f"{title_key}\n{body[:BODY_CHARS]}"


def topic_fingerprint(title) -> str:
    return _normalize(title)


class IdAllocator:
    """Turns fingerprints into ids, numbering repeats. Use one per document."""

    def __init__(self):
        self._seen: dict = {}

    def card_id(self, title, title_source, content_blocks: list) -> str:
        return self._allocate("c", card_fingerprint(title, title_source, content_blocks))

    def topic_id(self, title) -> str:
        return self._allocate("t", topic_fingerprint(title))

    def _allocate(self, prefix: str, fingerprint: str) -> str:
        base = f"{prefix}-{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:12]}"
        self._seen[base] = self._seen.get(base, 0) + 1
        return base if self._seen[base] == 1 else f"{base}-{self._seen[base]}"


def _normalize(text) -> str:
    return " ".join((text or "").split()).lower()


def _original_text(content_blocks: list) -> str:
    """Same text whether the card is whole or rebuilt from its saved parts: a split
    table repeats its header row on every part, so repeated rows count once."""
    pieces, notes, seen_rows = [], [], set()
    for block in content_blocks:
        if block["type"] == "table":
            for row in block.get("rows", []):
                if tuple(row) not in seen_rows:
                    seen_rows.add(tuple(row))
                    pieces.extend(row)
        elif block["type"] == "notes":
            notes.append(block.get("text", ""))
        else:
            pieces.append(block.get("text", ""))
    return _normalize(" ".join(pieces)) or _normalize(" ".join(notes))
