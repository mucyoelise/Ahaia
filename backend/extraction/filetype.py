import io
import zipfile

PDF_MAGIC = b"%PDF-"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")

# What each accepted extension's content should sniff as.
EXTENSION_KIND = {
    "pdf": "pdf",
    "pptx": "pptx",
    "docx": "docx",
    "ppt": "ole",
    "doc": "ole",
    "txt": "text",
    "md": "text",
}

SUPPORTED_EXTENSIONS = set(EXTENSION_KIND.keys())


def sniff_kind(data: bytes) -> str:
    """Identify a file's real type from its bytes, ignoring whatever extension
    it was uploaded with. Returns one of: pdf, pptx, docx, ole, zip-other, text, unknown."""
    head = data[:8]

    if head.startswith(PDF_MAGIC):
        return "pdf"

    if head.startswith(OLE_MAGIC):
        return "ole"  # legacy .doc / .ppt share this container signature

    if any(head.startswith(magic) for magic in ZIP_MAGICS):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            return "unknown"
        if "word/document.xml" in names:
            return "docx"
        if "ppt/presentation.xml" in names:
            return "pptx"
        return "zip-other"

    sample = data[:2048]
    if b"\x00" not in sample:
        for encoding in ("utf-8", "latin-1"):
            try:
                sample.decode(encoding)
                return "text"
            except UnicodeDecodeError:
                continue

    return "unknown"
