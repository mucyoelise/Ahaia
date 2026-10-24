import re

from .common import filename_title, looks_like_list_item, strip_list_prefix
from .errors import ExtractionError

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def extract(data: bytes, filename: str, kind: str) -> dict:
    text = _decode(data)

    if kind == "md":
        blocks = _parse_markdown(text)
    else:
        blocks = _parse_plain_text(text)

    if not blocks:
        raise ExtractionError("empty_document", "This file doesn't seem to contain any readable text.")

    first_heading = next((b["text"] for b in blocks if b["type"] == "heading"), None)

    return {
        "title": first_heading or filename_title(filename),
        "source_type": kind,
        "layout": "document",
        "blocks": blocks,
        "warnings": [],
    }


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _parse_plain_text(text: str) -> list:
    blocks = []
    for raw_paragraph in re.split(r"\n\s*\n", text):
        paragraph = " ".join(line.strip() for line in raw_paragraph.splitlines() if line.strip())
        if paragraph:
            blocks.append({"type": "paragraph", "text": paragraph, "location": {"page": 1}})
    return blocks


def _parse_markdown(text: str) -> list:
    blocks = []
    paragraph_lines: list = []

    def flush_paragraph():
        if paragraph_lines:
            blocks.append(
                {"type": "paragraph", "text": " ".join(paragraph_lines), "location": {"page": 1}}
            )
            paragraph_lines.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if not line:
            flush_paragraph()
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            flush_paragraph()
            level = len(heading_match.group(1))
            blocks.append(
                {"type": "heading", "level": level, "text": heading_match.group(2).strip(), "location": {"page": 1}}
            )
            continue

        if looks_like_list_item(line):
            flush_paragraph()
            indent = len(raw_line) - len(raw_line.lstrip())
            level = min(indent // 2, 3)
            blocks.append(
                {"type": "list_item", "level": level, "text": strip_list_prefix(line), "location": {"page": 1}}
            )
            continue

        paragraph_lines.append(line)

    flush_paragraph()
    return blocks
