from extraction import text_extractor
from extraction.errors import ExtractionError

from .blocks import card_word_count, dedupe_card_content, derive_fallback_title, detect_subheadings
from .documents import chunk_document_blocks
from .ids import IdAllocator
from .packing import drop_identical_neighbours, renumber_parts
from .pagination import paginate_card
from .slides import chunk_slides
from .text_utils import estimate_read_seconds, is_readable_text


def chunk_extracted(extracted: dict) -> dict:
    if not _is_readable(extracted["blocks"]):
        raise ExtractionError(
            "unreadable_content",
            "We couldn't read this file's text properly — it may be corrupted or in a "
            "format we don't fully support yet. Please try a different file.",
        )

    if extracted["layout"] == "slides":
        raw_topics = chunk_slides(extracted)
    else:
        raw_topics = chunk_document_blocks(extracted)

    topics = _finalize_topics(raw_topics)

    if not topics:
        raise ExtractionError(
            "no_learning_content",
            "We couldn't find any learning content to turn into cards in this file.",
        )

    return {
        "document": {
            "title": extracted["title"],
            "source_type": extracted["source_type"],
            "layout": extracted["layout"],
        },
        "warnings": extracted.get("warnings", []),
        "topics": topics,
    }


def chunk_pasted_text(text: str) -> dict:
    if not text or not text.strip():
        raise ExtractionError("empty_document", "Please paste some notes first.")
    extracted = text_extractor.extract(text.encode("utf-8"), "Pasted notes.md", kind="md")
    return chunk_extracted(extracted)


def _is_readable(blocks: list) -> bool:
    pieces = []
    for block in blocks:
        if block["type"] == "table":
            pieces.extend(cell for row in block["rows"] for cell in row)
        else:
            pieces.append(block.get("text", ""))
    return is_readable_text(" ".join(pieces))


def _finalize_topics(raw_topics: list) -> list:
    topics_out = []
    ids = IdAllocator()

    for topic_index, raw_topic in enumerate(raw_topics, start=1):
        topic_id = ids.topic_id(raw_topic["title"])
        cards_out = []
        order = 0

        for raw_card in raw_topic["cards"]:
            title = raw_card.get("title")
            title_source = raw_card.get("title_source", "generated_fallback")

            content = dedupe_card_content(raw_card["content"], title)
            content = detect_subheadings(content)

            if not title:
                title = derive_fallback_title(content) or raw_topic["title"]
                title_source = "generated_fallback"
                content = dedupe_card_content(content, title)  # title just derived from content itself

            parts = paginate_card(content)
            total_parts = len(parts)
            notes = [{"type": "notes", "text": raw_card["notes"]}] if raw_card.get("notes") else []
            group_id = ids.card_id(title, title_source, content + notes)

            for part_index, part_content in enumerate(parts, start=1):
                order += 1

                full_content = list(part_content)
                if part_index == total_parts:
                    full_content = full_content + notes

                word_count = card_word_count(part_content)
                cards_out.append(
                    {
                        "id": f"{group_id}-p{part_index}",
                        "topic_id": topic_id,
                        "title": title,
                        "order": order,
                        "content": full_content,
                        "source": raw_card.get("location") or {},
                        "word_count": word_count,
                        "estimated_read_seconds": estimate_read_seconds(word_count),
                        "title_source": title_source,
                        "part_number": part_index,
                        "total_parts": total_parts,
                        "group_id": group_id,
                    }
                )

        # Safety net: never two consecutive cards with the same body text.
        cards_out = renumber_parts(drop_identical_neighbours(cards_out))
        topics_out.append(
            {"id": topic_id, "title": raw_topic["title"], "order": topic_index, "cards": cards_out}
        )

    return topics_out
