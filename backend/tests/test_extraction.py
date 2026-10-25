import io

import pymupdf
import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from extraction import ExtractionError, extract_document

# ---------------------------------------------------------------------------
# Fixture builders — each returns raw bytes for a tiny sample file, built with
# the same libraries the extractor uses, so tests exercise real file formats
# instead of hand-rolled byte strings.
# ---------------------------------------------------------------------------


def build_pptx() -> bytes:
    prs = Presentation()

    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Introduction to Cells"
    body = slide.placeholders[1]
    body.text_frame.text = "Cells are the basic unit of life"
    nested = body.text_frame.add_paragraph()
    nested.text = "Discovered by Robert Hooke"
    nested.level = 1
    slide.notes_slide.notes_text_frame.text = "Remind students about the microscope demo"

    table_slide = prs.slides.add_slide(prs.slide_layouts[6])
    table_shape = table_slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1))
    table_shape.table.cell(0, 0).text = "Organelle"
    table_shape.table.cell(0, 1).text = "Function"
    table_shape.table.cell(1, 0).text = "Nucleus"
    table_shape.table.cell(1, 1).text = "Stores DNA"

    prs.slides.add_slide(prs.slide_layouts[6])  # empty slide, should be skipped

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_empty_pptx() -> bytes:
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_docx() -> bytes:
    doc = Document()
    doc.add_heading("Cell Biology Notes", level=0)
    doc.add_heading("Organelles", level=1)
    doc.add_paragraph("Every cell contains several key organelles.")
    doc.add_paragraph("Mitochondria produce energy", style="List Bullet")
    doc.add_paragraph("Ribosomes build proteins", style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Organelle"
    table.cell(0, 1).text = "Function"
    table.cell(1, 0).text = "Nucleus"
    table.cell(1, 1).text = "Stores DNA"
    doc.add_paragraph("Tables above summarize the key structures.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_empty_docx() -> bytes:
    doc = Document()
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_pdf_with_heading_and_wrapped_paragraph() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 80), "Chapter 1: Photosynthesis", fontsize=20, fontname="helv")
    page.insert_text((72, 120), "Plants convert sunlight into chemical energy through a pro-", fontsize=11, fontname="helv")
    page.insert_text((72, 138), "cess called photosynthesis, which occurs in chloroplasts.", fontsize=11, fontname="helv")
    page.insert_text((72, 170), "- Light reactions happen in the thylakoid", fontsize=11, fontname="helv")
    page.insert_text((72, 188), "- Dark reactions happen in the stroma", fontsize=11, fontname="helv")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_blank_pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_scanned_pdf() -> bytes:
    image_buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(200, 30, 30)).save(image_buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(pymupdf.Rect(50, 50, 150, 150), stream=image_buf.getvalue())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_encrypted_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Secret contents", fontsize=12)
    buf = io.BytesIO()
    doc.save(buf, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    return buf.getvalue()


def build_text(content: str) -> bytes:
    return content.encode("utf-8")


# ---------------------------------------------------------------------------
# PPTX
# ---------------------------------------------------------------------------


def test_pptx_extracts_title_bullets_notes_and_table():
    result = extract_document(build_pptx(), "lesson.pptx")

    assert result["source_type"] == "pptx"
    assert result["layout"] == "slides"
    assert result["title"] == "Introduction to Cells"

    types = [block["type"] for block in result["blocks"]]
    assert "slide_title" in types
    assert "list_item" in types
    assert "notes" in types
    assert "table" in types

    list_items = [b for b in result["blocks"] if b["type"] == "list_item"]
    assert [item["text"] for item in list_items] == [
        "Cells are the basic unit of life",
        "Discovered by Robert Hooke",
    ]
    assert list_items[1]["level"] == 1
    assert "Introduction to Cells" not in [item["text"] for item in list_items]  # title must not repeat as a bullet

    table_block = next(b for b in result["blocks"] if b["type"] == "table")
    assert table_block["rows"] == [["Organelle", "Function"], ["Nucleus", "Stores DNA"]]

    notes_block = next(b for b in result["blocks"] if b["type"] == "notes")
    assert "microscope demo" in notes_block["text"]


def test_pptx_skips_empty_slides():
    result = extract_document(build_pptx(), "lesson.pptx")
    slide_numbers = {block["location"]["slide"] for block in result["blocks"]}
    assert 3 not in slide_numbers  # the trailing empty slide contributes nothing


def test_pptx_empty_presentation_raises_empty_document():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_empty_pptx(), "blank.pptx")
    assert excinfo.value.code == "empty_document"


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------


def test_docx_extracts_headings_bullets_and_table_in_order():
    result = extract_document(build_docx(), "notes.docx")

    assert result["source_type"] == "docx"
    assert result["layout"] == "document"
    assert result["title"] == "Cell Biology Notes"

    types = [block["type"] for block in result["blocks"]]
    assert types == ["heading", "heading", "paragraph", "list_item", "list_item", "table", "paragraph"]

    table_block = result["blocks"][5]
    assert table_block["rows"] == [["Organelle", "Function"], ["Nucleus", "Stores DNA"]]


def test_docx_empty_document_raises_empty_document():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_empty_docx(), "blank.docx")
    assert excinfo.value.code == "empty_document"


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def test_pdf_detects_heading_rejoins_hyphenated_words_and_bullets():
    result = extract_document(build_pdf_with_heading_and_wrapped_paragraph(), "chapter1.pdf")

    assert result["source_type"] == "pdf"
    assert result["blocks"][0]["type"] == "heading"
    assert result["blocks"][0]["text"] == "Chapter 1: Photosynthesis"

    paragraph = next(b for b in result["blocks"] if b["type"] == "paragraph")
    assert "process" in paragraph["text"]  # the "pro-" / "cess" line wrap was rejoined
    assert "pro-cess" not in paragraph["text"]

    list_items = [b for b in result["blocks"] if b["type"] == "list_item"]
    assert len(list_items) == 2
    assert list_items[0]["text"] == "Light reactions happen in the thylakoid"


def test_pdf_password_protected_raises_clear_error():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_encrypted_pdf(), "secret.pdf")
    assert excinfo.value.code == "password_protected_pdf"


def test_pdf_blank_page_raises_empty_document():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_blank_pdf(), "blank.pdf")
    assert excinfo.value.code == "empty_document"


def test_pdf_scanned_image_only_raises_scanned_pdf_error():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_scanned_pdf(), "scan.pdf")
    assert excinfo.value.code == "scanned_pdf"


# ---------------------------------------------------------------------------
# TXT / MD
# ---------------------------------------------------------------------------


def test_txt_splits_into_paragraphs():
    content = "First paragraph line one.\nFirst paragraph line two.\n\nSecond paragraph."
    result = extract_document(build_text(content), "notes.txt")
    assert result["source_type"] == "txt"
    assert len(result["blocks"]) == 2
    assert result["blocks"][0]["text"] == "First paragraph line one. First paragraph line two."
    assert result["blocks"][1]["text"] == "Second paragraph."


def test_markdown_extracts_headings_and_lists():
    content = "# Lecture Title\n\nIntro paragraph here.\n\n## Section\n\n- point one\n- point two\n"
    result = extract_document(build_text(content), "notes.md")

    assert result["source_type"] == "md"
    assert result["title"] == "Lecture Title"

    types = [b["type"] for b in result["blocks"]]
    assert types == ["heading", "paragraph", "heading", "list_item", "list_item"]
    assert result["blocks"][0]["level"] == 1
    assert result["blocks"][2]["level"] == 2


def test_empty_text_file_raises_empty_document():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_text("   \n\n  "), "blank.txt")
    assert excinfo.value.code == "empty_document"


# ---------------------------------------------------------------------------
# Cross-cutting: wrong type, unsupported type, legacy formats, no data
# ---------------------------------------------------------------------------


def test_mismatched_extension_is_rejected():
    # Real PDF bytes uploaded with a .docx name should not be silently misread.
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_pdf_with_heading_and_wrapped_paragraph(), "notes.docx")
    assert excinfo.value.code == "corrupted_file"


def test_unsupported_extension_is_rejected():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(build_text("hello"), "notes.xlsx")
    assert excinfo.value.code == "unsupported_type"


def test_legacy_ppt_without_libreoffice_gives_friendly_error(monkeypatch):
    import extraction.legacy as legacy_module

    monkeypatch.setattr(legacy_module, "_find_soffice", lambda: None)
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(b"not a real ole file but has the right extension", "old.ppt")
    # Extension-sniffing runs before the legacy converter, so a non-OLE blob
    # is rejected as corrupted before we ever get to the "no LibreOffice" path.
    assert excinfo.value.code == "corrupted_file"


def test_legacy_doc_with_real_ole_header_but_no_libreoffice(monkeypatch):
    import extraction.legacy as legacy_module

    monkeypatch.setattr(legacy_module, "_find_soffice", lambda: None)
    ole_header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(ole_header, "old.doc")
    assert excinfo.value.code == "legacy_format_unsupported"


def test_empty_upload_is_rejected():
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(b"", "notes.txt")
    assert excinfo.value.code == "empty_document"


def test_file_too_large_is_rejected():
    from extraction.service import MAX_UPLOAD_BYTES

    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(ExtractionError) as excinfo:
        extract_document(oversized, "notes.txt")
    assert excinfo.value.code == "file_too_large"
