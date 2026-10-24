import io

from pptx import Presentation

from .common import filename_title, looks_like_template_name
from .errors import ExtractionError


def _shape_sort_key(shape):
    top = shape.top if shape.top is not None else 0
    left = shape.left if shape.left is not None else 0
    return (top, left)


def extract(data: bytes, filename: str) -> dict:
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(
            "corrupted_file",
            "This PowerPoint file looks corrupted and couldn't be opened. Try re-saving it and uploading again.",
        ) from exc

    blocks = []
    first_slide_title = None

    for slide_index, slide in enumerate(prs.slides, start=1):
        slide_blocks = []

        title_shape = slide.shapes.title
        if title_shape is not None and title_shape.has_text_frame:
            title_text = title_shape.text_frame.text.strip()
            if title_text:
                slide_blocks.append(
                    {"type": "slide_title", "text": title_text, "location": {"slide": slide_index}}
                )
                if first_slide_title is None:
                    first_slide_title = title_text

        title_element = title_shape._element if title_shape is not None else None
        other_shapes = [shape for shape in slide.shapes if shape._element is not title_element]
        other_shapes.sort(key=_shape_sort_key)

        for shape in other_shapes:
            if shape.has_table:
                table = shape.table
                rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                if any(any(cell for cell in row) for row in rows):
                    slide_blocks.append({"type": "table", "rows": rows, "location": {"slide": slide_index}})
                continue

            if not shape.has_text_frame:
                continue

            for paragraph in shape.text_frame.paragraphs:
                text = paragraph.text.strip()
                if not text:
                    continue
                slide_blocks.append(
                    {
                        "type": "list_item",
                        "level": paragraph.level or 0,
                        "text": text,
                        "location": {"slide": slide_index},
                    }
                )

        if slide.has_notes_slide:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()
            if notes_text:
                slide_blocks.append({"type": "notes", "text": notes_text, "location": {"slide": slide_index}})

        blocks.extend(slide_blocks)  # slides with no blocks are skipped automatically

    if not blocks:
        raise ExtractionError(
            "empty_document", "This presentation doesn't seem to contain any readable text."
        )

    return {
        "title": _document_title(prs, first_slide_title, filename),
        "source_type": "pptx",
        "layout": "slides",
        "blocks": blocks,
        "warnings": [],
    }


def _document_title(prs, first_slide_title, filename):
    # The title (visible, on-slide) slide text is trusted first — design-template
    # metadata (e.g. Canva's "Blue Modern Illustrative ... Presentation") is only used
    # as a fallback, and only when it doesn't look like a template name.
    if first_slide_title:
        return first_slide_title

    try:
        core_title = (prs.core_properties.title or "").strip()
    except Exception:
        core_title = ""
    if core_title and not looks_like_template_name(core_title):
        return core_title

    return filename_title(filename)
