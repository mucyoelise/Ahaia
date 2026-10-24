import io
import re

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .common import filename_title, looks_like_template_name
from .errors import ExtractionError

HEADING_STYLE_RE = re.compile(r"^heading\s*(\d)$", re.IGNORECASE)


def extract(data: bytes, filename: str) -> dict:
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(
            "corrupted_file",
            "This Word document looks corrupted and couldn't be opened. Try re-saving it and uploading again.",
        ) from exc

    blocks = []
    first_heading = None
    page = 1

    # python-docx exposes .paragraphs and .tables as two separate lists that lose
    # their relative order, so we walk the raw body XML to keep tables in place.
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            paragraph = Paragraph(child, document)
            block = _paragraph_block(paragraph, page)
            if block:
                blocks.append(block)
                if block["type"] == "heading" and first_heading is None:
                    first_heading = block["text"]
            if _has_page_break(paragraph):
                page += 1
        elif child.tag.endswith("}tbl"):
            table = Table(child, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if any(any(cell for cell in row) for row in rows):
                blocks.append({"type": "table", "rows": rows, "location": {"page": page}})

    if not blocks:
        raise ExtractionError("empty_document", "This document doesn't seem to contain any readable text.")

    return {
        "title": _document_title(document, first_heading, filename),
        "source_type": "docx",
        "layout": "document",
        "blocks": blocks,
        "warnings": [],
    }


def _paragraph_block(paragraph: Paragraph, page: int):
    text = paragraph.text.strip()
    if not text:
        return None

    style_name = (paragraph.style.name or "") if paragraph.style else ""

    if style_name.strip().lower() == "title":
        return {"type": "heading", "level": 1, "text": text, "location": {"page": page}}

    heading_match = HEADING_STYLE_RE.match(style_name.strip())
    if heading_match:
        level = min(int(heading_match.group(1)), 6)
        return {"type": "heading", "level": level, "text": text, "location": {"page": page}}

    if _is_list_paragraph(paragraph, style_name):
        return {"type": "list_item", "level": _list_level(paragraph), "text": text, "location": {"page": page}}

    return {"type": "paragraph", "text": text, "location": {"page": page}}


def _is_list_paragraph(paragraph: Paragraph, style_name: str) -> bool:
    if "list" in style_name.lower():
        return True
    ppr = paragraph._p.pPr
    return ppr is not None and ppr.numPr is not None


def _list_level(paragraph: Paragraph) -> int:
    ppr = paragraph._p.pPr
    if ppr is not None and ppr.numPr is not None and ppr.numPr.ilvl is not None:
        try:
            return max(0, int(ppr.numPr.ilvl.val))
        except (TypeError, ValueError):
            return 0
    return 0


def _has_page_break(paragraph: Paragraph) -> bool:
    for run in paragraph.runs:
        for br in run._r.findall(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br"
        ):
            if br.get(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type"
            ) == "page":
                return True
    return False


def _document_title(document, first_heading, filename):
    if first_heading:
        return first_heading

    try:
        core_title = (document.core_properties.title or "").strip()
    except Exception:
        core_title = ""
    if core_title and not looks_like_template_name(core_title):
        return core_title

    return filename_title(filename)
