"""Dev helper: runs extraction + chunking + LLM enhancement on a real file and
prints before/after for every card, so you can judge quality against real
lecture material before trusting it in the player.

Usage:
    backend/.venv/Scripts/python.exe backend/scripts/enhance_preview.py path/to/file.pptx

Requires LLM_PROVIDER/LLM_API_KEY to be set (backend/.env is loaded automatically).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from chunking import chunk_extracted  # noqa: E402
from extraction import extract_document  # noqa: E402
from llm import get_provider  # noqa: E402
from llm import service as llm_service  # noqa: E402

WRAP_WIDTH = 78


def wrap(text: str) -> str:
    import textwrap

    return "\n".join(textwrap.wrap(text, WRAP_WIDTH)) or text


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: enhance_preview.py path/to/file", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    data = path.read_bytes()

    provider = get_provider()
    if provider is None:
        print("No LLM provider configured (set LLM_PROVIDER and LLM_API_KEY in backend/.env).", file=sys.stderr)
        return 1
    print(f"Using provider: {provider.name} ({provider.model})\n")

    extracted = extract_document(data, path.name)
    result = chunk_extracted(extracted)

    for topic in result["topics"]:
        print("=" * WRAP_WIDTH)
        print(f"TOPIC: {topic['title']}")
        print("=" * WRAP_WIDTH)

        enhancement = llm_service.enhance_topic(provider, topic)
        enhanced_cards = enhancement["cards"]

        groups = llm_service.group_cards_by_group_id(topic)
        for group in groups:
            print(f"\n--- Card: {group['title']} (group_id={group['group_id']}) ---")
            print("\nBEFORE (lecturer's original):")
            print(wrap(group["text"]))

            enhanced = enhanced_cards.get(group["group_id"])
            if not enhanced:
                print("\nAFTER: (enhancement failed validation for this card — original is shown as-is)")
                continue

            print("\nAFTER (simplified by AI):")
            print(f"Title: {enhanced['title']}")
            print(wrap(enhanced["explanation"]))
            if enhanced["key_terms"]:
                print("\nKey terms:")
                for term in enhanced["key_terms"]:
                    print(f"  - {term['term']}: {term['definition']}")
            if enhanced["example"]:
                print("\nExample:")
                print(wrap(enhanced["example"]))
            print(f"\n(split into {enhanced['total_parts']} part(s) for the player)")

        if enhancement["quick_check"]:
            print("\n--- Quick check ---")
            for q in enhancement["quick_check"]:
                print(f"\nQ: {q['question']}")
                for i, option in enumerate(q["options"]):
                    marker = "*" if i == q["correct_index"] else " "
                    print(f"  [{marker}] {option}")
                print(f"  -> {q['explanation']}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
