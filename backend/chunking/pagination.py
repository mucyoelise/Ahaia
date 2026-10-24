import math

from .blocks import TARGET_MAX_WEIGHT, block_weight
from .text_utils import count_words, split_sentences

# How much smaller than the balanced target a trailing part can be before it gets
# folded into the previous part instead of standing alone as an awkward leftover.
_TINY_LAST_PART_RATIO = 0.4
# A subheading prefers to start a fresh part once the current one is already at
# least this full — a soft preference, not a hard rule (see _pack_units).
_SUBHEADING_BREAK_RATIO = 0.5


def paginate_card(content_blocks: list, max_weight: int = TARGET_MAX_WEIGHT) -> list:
    """Splits one card's content into 1+ "continuation" parts that each fit the
    target size, honoring (in order of priority): never separate a subheading from
    the content right after it, keep sub-bullets with their parent bullet, never
    split mid-sentence, prefer splitting before a subheading, and no tiny leftover
    part. Returns a list of content-block lists (one per part)."""
    if not content_blocks:
        return [content_blocks]

    units = _expand_oversized_units(_build_atomic_units(content_blocks), max_weight)
    total_weight = sum(_unit_weight(u) for u in units)

    if total_weight <= max_weight:
        return [_flatten(units)]

    target_parts = math.ceil(total_weight / max_weight)
    balanced_target = math.ceil(total_weight / target_parts)

    parts = _pack_units(units, balanced_target)
    parts = _rebalance_tiny_last_part(parts, balanced_target)
    return [part for part in parts if part] or [content_blocks]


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


def _pack_units(units: list, balanced_target: int) -> list:
    parts: list = []
    current: list = []
    current_weight = 0

    for unit in units:
        unit_weight = _unit_weight(unit)
        starts_with_subheading = unit[0]["type"] == "subheading"

        should_break = False
        if current and current_weight + unit_weight > balanced_target:
            should_break = True
        elif current and starts_with_subheading and current_weight >= balanced_target * _SUBHEADING_BREAK_RATIO:
            should_break = True  # prefer starting a fresh part right before a subheading

        if should_break:
            parts.append(current)
            current, current_weight = [], 0

        current.extend(unit)
        current_weight += unit_weight

    if current:
        parts.append(current)

    return parts


def _rebalance_tiny_last_part(parts: list, balanced_target: int) -> list:
    if len(parts) < 2:
        return parts
    last_weight = sum(block_weight(b) for b in parts[-1])
    if last_weight >= balanced_target * _TINY_LAST_PART_RATIO:
        return parts
    return parts[:-2] + [parts[-2] + parts[-1]]
