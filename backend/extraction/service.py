import os

from . import docx_extractor, legacy, pdf_extractor, pptx_extractor, text_extractor
from .errors import ExtractionError
from .filetype import EXTENSION_KIND, SUPPORTED_EXTENSIONS, sniff_kind

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def extract_document(data: bytes, filename: str) -> dict:
    if not data:
        raise ExtractionError("empty_document", "That file appears to be empty.")

    if len(data) > MAX_UPLOAD_BYTES:
        raise ExtractionError(
            "file_too_large", "That file is larger than 25 MB. Please upload a smaller file.", 413
        )

    extension = os.path.splitext(filename or "")[1].lstrip(".").lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ExtractionError(
            "unsupported_type",
            "We support .pdf, .pptx, .ppt, .docx, .doc, .txt and .md files. Please upload one of those.",
        )

    actual_kind = sniff_kind(data)
    expected_kind = EXTENSION_KIND[extension]
    if actual_kind != expected_kind:
        raise ExtractionError(
            "corrupted_file",
            f"This file doesn't look like a valid .{extension} file. "
            "It may be corrupted, or saved with the wrong extension.",
        )

    if extension == "pdf":
        return pdf_extractor.extract(data, filename)
    if extension == "pptx":
        return pptx_extractor.extract(data, filename)
    if extension == "docx":
        return docx_extractor.extract(data, filename)
    if extension in ("txt", "md"):
        return text_extractor.extract(data, filename, kind=extension)
    if extension in ("ppt", "doc"):
        return legacy.convert_and_extract(data, filename, extension)

    raise ExtractionError("unsupported_type", "We don't support that file type yet.")
