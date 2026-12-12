import re

from .blocks import TARGET_MAX_WEIGHT, block_weight
from .text_utils import count_words, split_sentences

# One definition of "full": a part is filled up to max_weight (the same block_weight
# estimate used everywhere in chunking) before a continuation part is started, so a
# card only says "Continues on next card" when it is genuinely full.
#
# A part lighter than this fraction of max_weight is a sliver nobody should have to
# swipe to: it is folded into a neighbour when that fits within _OVERFLOW_TOLERANCE,
# otherwise whole units are moved over from the previous part to give it body.
_TINY_PART_RATIO = 0.25
# How far over max_weight a part may run to avoid a tiny continuation part.
_OVERFLOW_TOLERANCE = 1.1
# A part that is just one short line (at most this many weight units) is never left
# on its own card, even if keeping it means running further over max_weight — the
# player shrinks the font or scrolls rather than cut anything off.
_SHORT_LINE_WEIGHT = 16
# A subheading starts a fresh part only once the current part is nearly full —
# otherwise it stays on the same screen so space isn't wasted.
_SUBHEADING_BREAK_RATIO = 0.85

# A line pointing at a visual that extraction can't carry over ("the diagram
# below shows...", "as shown in the figure"). The visual isn't in the text, so the
# line is kept with the text before it rather than stranded on a card of its own.
_LEAD_IN_MAX_WORDS = 25
_FIGURE_REF_RE = re.compile(
    r"\b(diagram|figure|fig\.|image|picture|illustration|chart|graph|screenshot|table)s?\b"
    r".{0,40}\b(below|bellow|above|following|shown|shows|illustrates)\b"
    r"|\b(below|bellow|above|following|shown in)\b.{0,30}\b(diagram|figure|fig\.|image|picture|illustration|chart|graph)s?\b",
    re.IGNORECASE,
)


def paginate_card(content_blocks: list, max_weight: int = TARGET_MAX_WEIGHT) -> list:
    """Splits one card's content into 1+ "continuation" parts that each fit the
    target size, honoring (in order of priority): never separate a subheading from
    the content right after it, keep sub-bullets with their parent bullet, keep a
    lead-in line ("...as follows:") with what it introduces, never split
    mid-sentence, prefer splitting before a subheading, and never leave a tiny part
    or a single short line on its own card. Returns a list of content-block lists
    (one per part)."""
    if not content_blocks:
        return [content_blocks]

    units = _expand_oversized_units(_build_atomic_units(content_blocks), max_weight)
    units = _attach_lead_ins(units)
    total_weight = sum(_unit_weight(u) for u in units)

    # Just over capacity: one slightly fuller card beats two half-empty ones (the
    # player shrinks the font a step if it really doesn't fit the screen).
    if total_weight <= max_weight * _OVERFLOW_TOLERANCE:
        return [_flatten(units)]

    parts = _pack_units(units, max_weight)
    parts = _fix_tiny_parts(parts, max_weight)
    return [_flatten(part) for part in parts if part] or [content_blocks]


def _unit_weight(unit: list) -> int:
    return sum(block_weight(b) for b in unit)


def _flatten(units: list) -> list:
    return [block for unit in units for block in unit]


def _build_atomic_units(content_blocks: list) -> list:
    """Groups blocks that must never be separated: a list item with its deeper-level
    sub-bullets, and a subheading with the single block right after it."""
    units = []
    i = 0
    n = len(content_blocks)
    while i < n:
        block = content_blocks[i]

        if block["type"] == "list_item":
            group = [block]
            base_level = block.get("level", 0)
            j = i + 1
            while (
                j < n
                and content_blocks[j]["type"] == "list_item"
                and content_blocks[j].get("level", 0) > base_level
            ):
                group.append(content_blocks[j])
                j += 1
            units.append(group)
            i = j
            continue

        if block["type"] == "subheading" and i + 1 < n:
            units.append([block, content_blocks[i + 1]])
            i += 2
            continue

        units.append([block])
        i += 1

    return units


def _expand_oversized_units(units: list, max_weight: int) -> list:
    expanded = []
    for unit in units:
        if _unit_weight(unit) <= max_weight:
            expanded.append(unit)
            continue

        if len(unit) == 1 and unit[0]["type"] in ("paragraph", "list_item"):
            expanded.extend([[b] for b in _split_text_block(unit[0], max_weight)])
        elif len(unit) == 1 and unit[0]["type"] == "table":
            expanded.extend([[b] for b in _split_table_block(unit[0], max_weight)])
        else:
            # A subheading+content pair, or a bullet with its sub-bullets, that's
            # still oversized: keep it intact rather than break the "don't separate"
            # rule — it may run slightly over the target as a last resort.
            expanded.append(unit)
    return expanded


def _split_text_block(block: dict, max_weight: int) -> list:
    """Splits one oversized paragraph/list item at real sentence ends only —
    never mid-sentence, never on an abbreviation, initial, or decimal number."""
    sentences = split_sentences(block.get("text", ""))
    if len(sentences) <= 1:
        return [block]

    budget = max(max_weight - 4, 10)  # leave room for this block's own padding
    chunks, current, current_words = [], [], 0
    for sentence in sentences:
        words = count_words(sentence)
        if current and current_words + words > budget:
            chunks.append(" ".join(current))
            current, current_words = [], 0
        current.append(sentence)
        current_words += words
    if current:
        chunks.append(" ".join(current))

    return [{**block, "text": chunk} for chunk in chunks]


def _split_table_block(block: dict, max_weight: int) -> list:
    """Splits a very long table by rows, repeating the header row on every part."""
    rows = block.get("rows", [])
    if len(rows) <= 1:
        return [block]

    header, body_rows = rows[0], rows[1:]
    header_weight = sum(count_words(cell) for cell in header) + 3
    budget = max(max_weight - 3, 15)

    chunks, current, current_weight = [], [], header_weight
    for row in body_rows:
        row_weight = sum(count_words(cell) for cell in row) + 3
        if current and current_weight + row_weight > budget:
            chunks.append({"type": "table", "rows": [header] + current})
            current, current_weight = [], header_weight
        current.append(row)
        current_weight += row_weight
    if current:
        chunks.append({"type": "table", "rows": [header] + current})

    return chunks if chunks else [block]


def _pack_units(units: list, max_weight: int) -> list:
    """Greedily fills each part up to max_weight. Returns parts as lists of units."""
    parts: list = []
    current: list = []
    current_weight = 0

    for unit in units:
        unit_weight = _unit_weight(unit)
        starts_with_subheading = unit[0]["type"] == "subheading"

        should_break = False
        if current and current_weight + unit_weight > max_weight:
            should_break = True
        elif current and starts_with_subheading and current_weight >= max_weight * _SUBHEADING_BREAK_RATIO:
            should_break = True  # part is already nearly full: start the new section fresh

        if should_break:
            parts.append(current)
            current, current_weight = [], 0

        current.append(unit)
        current_weight += unit_weight

    if current:
        parts.append(current)

    return parts


def _part_weight(part: list) -> int:
    return sum(_unit_weight(u) for u in part)


def _is_lead_in(block: dict) -> bool:
    if block["type"] not in ("paragraph", "list_item"):
        return False
    text = block.get("text", "").strip()
    if text.endswith(":"):
        return True
    # Only a short line is "just a pointer"; a long paragraph that mentions a figure
    # in passing is real content and is paginated normally.
    return count_words(text) <= _LEAD_IN_MAX_WORDS and bool(_FIGURE_REF_RE.search(text))


def _attach_lead_ins(units: list) -> list:
    """A unit ending in a lead-in line is joined to its neighbour: to the next unit
    when it ends with a colon and something follows (it introduces that content),
    otherwise to the previous unit (it refers to a figure that isn't in the text)."""
    result: list = []
    pending_intro = None
    for index, unit in enumerate(units):
        if pending_intro is not None:
            unit = pending_intro + unit
            pending_intro = None
        last_block = unit[-1]
        is_last = index == len(units) - 1
        if _is_lead_in(last_block):
            if not is_last and last_block.get("text", "").strip().endswith(":"):
                pending_intro = unit
                continue
            if result and len(unit) == 1:
                result[-1] = result[-1] + unit
                continue
        result.append(unit)
    if pending_intro is not None:
        if result:
            result[-1] = result[-1] + pending_intro
        else:
            result.append(pending_intro)
    return result


def _is_short_line(part: list) -> bool:
    return len(part) == 1 and _part_weight(part) <= _SHORT_LINE_WEIGHT


def _fix_tiny_parts(parts: list, max_weight: int) -> list:
    """No part may be a near-empty sliver: merge it into a neighbour when the result
    still fits (within the small overflow tolerance), otherwise rebalance by moving
    units over from the previous part; a lone short line is always merged."""
    parts = [list(p) for p in parts]
    min_weight = max_weight * _TINY_PART_RATIO
    limit = max_weight * _OVERFLOW_TOLERANCE

    i = 0
    while i < len(parts) and len(parts) > 1:
        weight = _part_weight(parts[i])
        if weight >= min_weight:
            i += 1
            continue

        has_prev, has_next = i > 0, i + 1 < len(parts)
        if has_prev and _part_weight(parts[i - 1]) + weight <= limit:
            parts[i - 1] += parts.pop(i)
            continue
        if has_next and weight + _part_weight(parts[i + 1]) <= limit:
            parts[i] += parts.pop(i + 1)
            continue

        if has_prev:
            prev, part = parts[i - 1], parts[i]
            while len(prev) > 1 and _part_weight(part) < min_weight:
                moved_weight = _unit_weight(prev[-1])
                # never make the previous part lighter than this one
                if _part_weight(prev) - moved_weight < _part_weight(part) + moved_weight:
                    break
                part.insert(0, prev.pop())

        if _part_weight(parts[i]) < min_weight and _is_short_line(parts[i]):
            if has_prev:
                parts[i - 1] += parts.pop(i)
            else:
                parts[i] += parts.pop(i + 1)
            continue
        i += 1

    return parts
