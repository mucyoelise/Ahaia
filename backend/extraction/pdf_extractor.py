from collections import Counter

import pymupdf

from .common import (
    filename_title,
    looks_like_list_item,
    looks_like_page_number,
    looks_like_template_name,
    make_warning,
    strip_list_prefix,
)
from .errors import ExtractionError

BOLD_FLAG = 1 << 4  # PyMuPDF span flags bit for bold glyphs

HEADING_SIZE_RATIO = 1.15  # a line is a heading candidate once it's 15% bigger than body text
BOLD_HEADING_RATIO = 1.05  # bold text only counts as a heading if it's also a bit bigger
MAX_HEADING_CHARS = 120  # long bold/large lines are emphasis within a paragraph, not a heading
HEADER_FOOTER_ZONE = 0.12  # top/bottom 12% of the page treated as the header/footer band
HEADER_FOOTER_MIN_PAGES = 3
HEADER_FOOTER_MIN_RATIO = 0.5
PARAGRAPH_GAP_RATIO = 1.6  # vertical gap bigger than 1.6x line height starts a new paragraph
SLIDE_STYLE_MAX_AVG_CHARS = 600
SLIDE_STYLE_MIN_LANDSCAPE_RATIO = 0.6


def extract(data: bytes, filename: str) -> dict:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(
            "corrupted_file",
            "This PDF looks corrupted and couldn't be opened. Try re-saving or re-exporting it.",
        ) from exc

    if doc.is_encrypted and not doc.authenticate(""):
        raise ExtractionError(
            "password_protected_pdf",
            "This PDF is password-protected. Please upload a version without a password.",
        )

    if doc.page_count == 0:
        raise ExtractionError("empty_document", "This PDF has no pages.")

    pages_raw = [_extract_page_lines(page) for page in doc]
    body_size = _compute_body_size(pages_raw)
    heading_sizes = _ranked_heading_sizes(pages_raw, body_size)
    removed_texts = _find_repeated_lines(doc, pages_raw)

    blocks = []
    unreadable_pages = []
    total_chars = 0
    landscape_pages = 0

    for page_index, page in enumerate(doc):
        page_no = page_index + 1
        lines = pages_raw[page_index]
        has_image = _page_has_image(page)

        if page.rect.width > page.rect.height:
            landscape_pages += 1

        visible_lines = [
            line
            for line in lines
            if line["text"] not in removed_texts and not looks_like_page_number(line["text"])
        ]

        if not visible_lines:
            if lines or has_image:
                unreadable_pages.append(page_no)
            continue

        total_chars += sum(len(line["text"]) for line in visible_lines)

        table_items = _extract_tables(page, page_no)
        table_boxes = [item[2] for item in table_items]
        text_lines = [line for line in visible_lines if not _inside_any(line["bbox"], table_boxes)]

        page_items = _classify_and_merge(text_lines, body_size, heading_sizes, page_no)
        page_items.extend((y0, block) for y0, block, _bbox in table_items)
        page_items.sort(key=lambda item: item[0])

        blocks.extend(block for _y0, block in page_items)

    if not blocks and not unreadable_pages:
        raise ExtractionError("empty_document", "This PDF doesn't seem to contain any readable text.")

    if not blocks and unreadable_pages:
        raise ExtractionError(
            "scanned_pdf",
            "This PDF looks like scanned images, so we can't read its text yet.",
        )

    warnings = []
    if unreadable_pages:
        warnings.append(
            make_warning(
                "unreadable_pages",
                _unreadable_pages_message(unreadable_pages),
            )
        )

    layout = "document"
    if doc.page_count > 0:
        avg_chars = total_chars / doc.page_count
        if (
            landscape_pages / doc.page_count >= SLIDE_STYLE_MIN_LANDSCAPE_RATIO
            and avg_chars <= SLIDE_STYLE_MAX_AVG_CHARS
        ):
            layout = "slides"
            _promote_first_heading_per_page(blocks)

    first_heading = next((b["text"] for b in blocks if b["type"] in ("heading", "slide_title")), None)
    metadata_title = (doc.metadata.get("title") or "").strip()
    if first_heading:
        title = first_heading
    elif metadata_title and not looks_like_template_name(metadata_title):
        title = metadata_title
    else:
        title = filename_title(filename)

    return {
        "title": title,
        "source_type": "pdf",
        "layout": layout,
        "blocks": blocks,
        "warnings": warnings,
    }


def _unreadable_pages_message(pages: list) -> str:
    if len(pages) == 1:
        where = f"Page {pages[0]}"
    else:
        where = "Pages " + ", ".join(str(p) for p in pages)
    return f"{where} looked like scanned images or had no readable text, so they were skipped."


def _page_has_image(page) -> bool:
    text_dict = page.get_text("dict")
    return any(block.get("type") == 1 for block in text_dict.get("blocks", []))


def _extract_page_lines(page) -> list:
    text_dict = page.get_text("dict")
    lines = []
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(span.get("text", "") for span in spans).strip()
            if not text:
                continue
            size = max((span.get("size", 0) for span in spans), default=0)
            bold = any(
                (span.get("flags", 0) & BOLD_FLAG) or "bold" in (span.get("font") or "").lower()
                for span in spans
            )
            lines.append(
                {
                    "text": text,
                    "size": round(size, 1),
                    "bold": bold,
                    "bbox": tuple(line.get("bbox", (0, 0, 0, 0))),
                }
            )
    return lines


def _compute_body_size(pages_raw: list) -> float:
    weighted = Counter()
    for lines in pages_raw:
        for line in lines:
            weighted[line["size"]] += len(line["text"])
    if not weighted:
        return 11.0
    return weighted.most_common(1)[0][0]


def _is_heading_candidate(line: dict, body_size: float) -> bool:
    if len(line["text"]) > MAX_HEADING_CHARS:
        return False
    if line["size"] >= body_size * HEADING_SIZE_RATIO:
        return True
    return bool(line["bold"] and line["size"] >= body_size * BOLD_HEADING_RATIO)


def _ranked_heading_sizes(pages_raw: list, body_size: float) -> dict:
    sizes = sorted(
        {line["size"] for lines in pages_raw for line in lines if _is_heading_candidate(line, body_size)},
        reverse=True,
    )
    return {size: min(index + 1, 4) for index, size in enumerate(sizes)}


def _find_repeated_lines(doc, pages_raw: list) -> set:
    if doc.page_count < HEADER_FOOTER_MIN_PAGES:
        return set()

    occurrences: dict = {}
    for page_index, lines in enumerate(pages_raw):
        page_height = doc[page_index].rect.height
        top_zone = page_height * HEADER_FOOTER_ZONE
        bottom_zone = page_height * (1 - HEADER_FOOTER_ZONE)
        for line in lines:
            y0, y1 = line["bbox"][1], line["bbox"][3]
            if y1 <= top_zone or y0 >= bottom_zone:
                occurrences.setdefault(line["text"], set()).add(page_index)

    threshold = max(HEADER_FOOTER_MIN_PAGES, round(doc.page_count * HEADER_FOOTER_MIN_RATIO))
    return {text for text, pages in occurrences.items() if len(pages) >= threshold}


def _inside_any(bbox, boxes) -> bool:
    cx = (bbox[0] + bbox[2]) / 2
    cy = (bbox[1] + bbox[3]) / 2
    for box in boxes:
        if box[0] <= cx <= box[2] and box[1] <= cy <= box[3]:
            return True
    return False


def _classify_and_merge(lines: list, body_size: float, heading_sizes: dict, page_no: int) -> list:
    items = []
    paragraph_parts: list = []
    paragraph_y0 = None
    last_bottom = None
    last_height = None

    def flush():
        nonlocal paragraph_parts, paragraph_y0, last_bottom, last_height
        if paragraph_parts:
            items.append(
                (paragraph_y0, {"type": "paragraph", "text": "".join(paragraph_parts).strip(), "location": {"page": page_no}})
            )
        paragraph_parts = []
        paragraph_y0 = None
        last_bottom = None
        last_height = None

    left_margin = min((line["bbox"][0] for line in lines), default=0)

    for line in lines:
        y0, y1 = line["bbox"][1], line["bbox"][3]
        height = max(y1 - y0, 1.0)

        # A gap much bigger than the current line height means a paragraph break
        # (or a skipped heading/list line), not just normal line spacing — PyMuPDF's
        # own "block" grouping doesn't reliably line up with visual paragraphs.
        if last_bottom is not None and (y0 - last_bottom) > last_height * PARAGRAPH_GAP_RATIO:
            flush()

        if _is_heading_candidate(line, body_size):
            flush()
            level = heading_sizes.get(line["size"], 4)
            items.append((y0, {"type": "heading", "level": level, "text": line["text"], "location": {"page": page_no}}))
            continue

        if looks_like_list_item(line["text"]):
            flush()
            indent = line["bbox"][0] - left_margin
            level = max(0, min(int(indent // 18), 3))
            items.append(
                (
                    y0,
                    {
                        "type": "list_item",
                        "level": level,
                        "text": strip_list_prefix(line["text"]),
                        "location": {"page": page_no},
                    },
                )
            )
            continue

        if paragraph_y0 is None:
            paragraph_y0 = y0

        if paragraph_parts:
            previous = paragraph_parts[-1]
            if previous.endswith("-") and len(previous) >= 2 and previous[-2].isalpha():
                paragraph_parts[-1] = previous[:-1]
            else:
                paragraph_parts.append(" ")
        paragraph_parts.append(line["text"])
        last_bottom = y1
        last_height = height

    flush()
    return items


def _extract_tables(page, page_no: int) -> list:
    try:
        found = page.find_tables()
    except Exception:
        return []

    items = []
    for table in found.tables:
        try:
            rows = [[("" if cell is None else str(cell).strip()) for cell in row] for row in table.extract()]
        except Exception:
            continue
        if not any(any(cell for cell in row) for row in rows):
            continue
        bbox = tuple(table.bbox)
        items.append((bbox[1], {"type": "table", "rows": rows, "location": {"page": page_no}}, bbox))
    return items


def _promote_first_heading_per_page(blocks: list) -> None:
    converted_pages = set()
    for block in blocks:
        if block["type"] != "heading":
            continue
        page_no = block["location"].get("page")
        if page_no in converted_pages:
            continue
        block["type"] = "slide_title"
        block.pop("level", None)
        converted_pages.add(page_no)
