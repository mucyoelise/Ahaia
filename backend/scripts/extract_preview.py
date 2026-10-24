"""Dev helper: run the document extractor against a real file and print the
result in a readable way, so you can sanity-check it against actual lecture
material before step 3 (chunking) builds on top of it.

Usage:
    backend/.venv/Scripts/python.exe backend/scripts/extract_preview.py path/to/file.pptx
    backend/.venv/Scripts/python.exe backend/scripts/extract_preview.py path/to/file.pdf --json
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extraction import ExtractionError, extract_document  # noqa: E402

BLOCK_PREVIEW_CHARS = 100


def describe_block(block: dict) -> str:
    location = block.get("location", {})
    where = ", ".join(f"{k}={v}" for k, v in location.items())
    block_type = block["type"]

    if block_type == "heading":
        return f"[{where}] H{block['level']}: {block['text']}"
    if block_type == "slide_title":
        return f"[{where}] TITLE: {block['text']}"
    if block_type == "list_item":
        indent = "  " * block["level"]
        return f"[{where}] {indent}- {block['text']}"
    if block_type == "notes":
        return f"[{where}] NOTES: {_truncate(block['text'])}"
    if block_type == "paragraph":
        return f"[{where}] {_truncate(block['text'])}"
    if block_type == "table":
        rows = block["rows"]
        preview = " | ".join(rows[0]) if rows else ""
        return f"[{where}] TABLE ({len(rows)} rows): {_truncate(preview)}"
    return f"[{where}] {block_type}: {block}"


def _truncate(text: str) -> str:
    text = text.replace("\n", " ")
    if len(text) <= BLOCK_PREVIEW_CHARS:
        return text
    return text[:BLOCK_PREVIEW_CHARS] + "..."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="Path to a .pptx, .pdf, .docx, .txt or .md file")
    parser.add_argument("--json", action="store_true", help="Print the raw JSON instead of a readable preview")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"File not found: {path}", file=sys.stderr)
        return 1

    data = path.read_bytes()

    try:
        result = extract_document(data, path.name)
    except ExtractionError as error:
        print(f"Extraction failed [{error.code}]: {error.message}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    print(f"Title:       {result['title']}")
    print(f"Source type: {result['source_type']}")
    print(f"Layout:      {result['layout']}")
    print(f"Blocks:      {len(result['blocks'])}")
    if result["warnings"]:
        print("Warnings:")
        for warning in result["warnings"]:
            print(f"  - [{warning['code']}] {warning['message']}")
    print("-" * 70)
    for block in result["blocks"]:
        print(describe_block(block))

    return 0


if __name__ == "__main__":
    sys.exit(main())
