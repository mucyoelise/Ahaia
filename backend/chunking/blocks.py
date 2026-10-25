from .text_utils import count_words, is_noise_text, truncate_words

# These are "weight" units, not pure word counts — see block_weight(). Tuned so a
# single card's content comfortably fits a phone screen at the player's current font
# size without scrolling (see chunking/pagination.py and the frontend layout fix).
TARGET_MAX_WEIGHT = 80
TARGET_MIN_WEIGHT = 25

_SUBHEADING_MAX_WORDS = 4
_MIN_FOLLOWING_WORDS = 6


def content_block(block: dict) -> dict:
    """Extraction block -> card content block (drops per-block `location`; the
    card carries one `source` for the whole thing)."""
    if block["type"] == "table":
        return {"type": "table", "rows": block["rows"]}
    if block["type"] == "list_item":
        return {"type": "list_item", "level": block.get("level", 0), "text": block["text"]}
    if block["type"] == "notes":
        return {"type": "notes", "text": block["text"]}
    return {"type": "paragraph", "text": block["text"]}


def block_word_count(block: dict) -> int:
    if block["type"] == "table":
        return sum(count_words(cell) for row in block["rows"] for cell in row)
    return count_words(block.get("text", ""))


def card_word_count(content_blocks: list) -> int:
    """Real word count — what's shown to the student and fed into the 200wpm
    read-time estimate. Never includes notes (collapsible, not primary content)."""
    return sum(block_word_count(b) for b in content_blocks if b["type"] != "notes")


def block_weight(block: dict) -> int:
    """Approximate vertical space a block takes, not just its word count — bullets,
    subheadings and tables render far taller per word than flowing paragraph text
    (bullet markers, line breaks, icon padding), so sizing cards on word count alone
    still let them overflow the screen. Used only for split/merge decisions, never
    shown to the student."""
    words = block_word_count(block)
    if block["type"] == "subheading":
        return words + 6
    if block["type"] == "list_item":
        return words + 4
    if block["type"] == "table":
        return words + len(block.get("rows", [])) * 3
    return words


def card_weight(content_blocks: list) -> int:
    return sum(block_weight(b) for b in content_blocks if b["type"] != "notes")


def is_noise_block(block: dict) -> bool:
    if block["type"] == "heading":
        return False  # headings define structure, never noise
    if block["type"] == "table":
        return not any(any(cell.strip() for cell in row) for row in block.get("rows", []))
    return is_noise_text(block.get("text", ""))


def derive_fallback_title(content_blocks: list, max_words: int = 8):
    for block in content_blocks:
        if block["type"] in ("paragraph", "list_item", "subheading") and block.get("text", "").strip():
            return truncate_words(block["text"], max_words)
    for block in content_blocks:
        if block["type"] == "table":
            for row in block["rows"]:
                for cell in row:
                    if cell.strip():
                        return truncate_words(cell, max_words)
    return None


def normalize_for_compare(text: str) -> str:
    return " ".join((text or "").split()).strip().lower()


def dedupe_card_content(content_blocks: list, title: str = None) -> list:
    """Design-template slides often repeat the same text in multiple overlapping text
    boxes (the card title showing up again as a bullet, or the exact same bullet twice).
    Drops any block that echoes the card title, and any exact repeat of an earlier block
    (keeping the first occurrence)."""
    title_key = normalize_for_compare(title) if title else None
    seen = set()
    result = []
    for block in content_blocks:
        if block["type"] == "table":
            key = ("table", tuple(tuple(row) for row in block["rows"]))
        else:
            text_key = normalize_for_compare(block.get("text", ""))
            if title_key and text_key == title_key:
                continue
            key = (block["type"], text_key)
        if key in seen:
            continue
        seen.add(key)
        result.append(block)
    return result


def _looks_like_label(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped or stripped[-1] in ".!?;,":
        return False
    core = stripped[:-1] if stripped.endswith(":") else stripped
    words = core.split()
    return 1 <= len(words) <= _SUBHEADING_MAX_WORDS


def _is_longer_content(block: dict) -> bool:
    if block["type"] == "table":
        return True
    return block_word_count(block) >= _MIN_FOLLOWING_WORDS


def detect_subheadings(content_blocks: list) -> list:
    """A short label-like line ("Definition", "Goal", "Example:") immediately followed
    by real content is a sub-heading for that content, not a bullet point of its own —
    common in template slide decks that use a label text box above each section."""
    result = []
    n = len(content_blocks)
    for i, block in enumerate(content_blocks):
        if block["type"] in ("paragraph", "list_item") and _looks_like_label(block.get("text", "")):
            next_block = content_blocks[i + 1] if i + 1 < n else None
            if next_block is not None and _is_longer_content(next_block):
                result.append({"type": "subheading", "text": block["text"]})
                continue
        result.append(block)
    return result
