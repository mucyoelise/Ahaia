"""Card packing on display (chunking/packing.py): as few cards as possible, each as
full as it can be, no duplicated text and no bare "CONT..." titles — for both the
original text and the AI-simplified text."""

from chunking import chunk_pasted_text
from chunking.blocks import TARGET_MAX_WEIGHT, card_weight
from chunking.packing import drop_identical_neighbours, pack_topics
from documents_store import _progress_with_aliases


def _words(n: int, prefix: str) -> str:
    return " ".join(f"{prefix}{i}" for i in range(n)) + "."


def _card(card_id, group_id, title, text, part=1, total=1, title_source="slide_title"):
    return {
        "id": card_id, "topic_id": "topic-1", "title": title, "order": 0,
        "content": [{"type": "paragraph", "text": text}], "source": {"slide": 1},
        "word_count": len(text.split()), "estimated_read_seconds": 10,
        "title_source": title_source, "part_number": part, "total_parts": total, "group_id": group_id,
    }


def _old_software_evolution_topic():
    """How a document saved before the fix stores cards 8-11 of the Software
    Engineering deck: a short "SOFTWARE EVOLUTION" card, then a separate "CONT..."
    group split into 3 parts from the long original text."""
    return {
        "id": "topic-1", "title": "Software Engineering", "order": 1,
        "cards": [
            _card("card-8", "card-group-8", "SOFTWARE EVOLUTION", _words(25, "evo")),
            _card("card-9", "card-group-9", "CONT...", _words(70, "a"), 1, 3),
            _card("card-10", "card-group-9", "CONT...", _words(70, "b"), 2, 3),
            _card("card-11", "card-group-9", "CONT...", _words(60, "c"), 3, 3),
        ],
    }


SIMPLIFIED_DIAGRAM = (
    "The evolution diagram shows that it starts with gathering requirements, then a "
    "prototype is built and shown to users, and changes continue until the software is ready."
)


def _old_enhancement():
    return {
        "card-group-8": {
            "title": "SOFTWARE EVOLUTION", "explanation": "Software evolution is how a product is built and then keeps changing over time.",
            "key_terms": [{"term": "evolution", "definition": "change over time"}], "example": None,
            "parts": [[{"type": "paragraph", "text": "unused"}]], "total_parts": 1,
        },
        "card-group-9": {
            "title": "CONT...", "explanation": SIMPLIFIED_DIAGRAM, "key_terms": [], "example": None,
            "parts": [[{"type": "paragraph", "text": SIMPLIFIED_DIAGRAM}]], "total_parts": 1,
        },
    }


def _body(card) -> str:
    return " ".join(b.get("text", "") for b in card["content"] if b["type"] != "notes")


# ---------------------------------------------------------------------------
# Continuations are packed into the previous card
# ---------------------------------------------------------------------------


def test_half_full_card_and_cont_slide_become_one_card_with_first_title():
    text = (
        "# Software Engineering\n\n## SOFTWARE PARADIGMS\n\n"
        "A software paradigm is the approach taken to build software: its methods, tools and processes.\n\n"
        "## CONT...\n\nThe diagram bellow shows the categories involved:\n"
    )
    cards = [c for t in chunk_pasted_text(text)["topics"] for c in t["cards"]]
    assert len(cards) == 1
    assert cards[0]["title"] == "SOFTWARE PARADIGMS"
    assert cards[0]["total_parts"] == 1

    # the same for a document saved before the fix, re-packed when it is read
    topic = {"id": "topic-1", "title": "SE", "order": 1, "cards": [
        _card("card-1", "card-group-1", "SOFTWARE PARADIGMS", _words(25, "p")),
        _card("card-2", "card-group-2", "CONT...", "The diagram bellow shows the categories involved:"),
    ]}
    packed, alias = pack_topics([topic])
    assert [c["title"] for c in packed[0]["cards"]] == ["SOFTWARE PARADIGMS"]
    assert alias == {"card-group-2": "card-group-1"}


def test_overflowing_continuation_makes_two_cards_with_the_original_title():
    full = "\n".join(f"- {_words(14, c)}" for c in "abcde")  # 5 x (14 + 4) = 90: over capacity
    more = "\n".join(f"- {_words(14, c)}" for c in "fgh")
    text = f"# SE\n\n## Software Evolution\n\n{full}\n\n## Software Evolution (cont.)\n\n{more}\n"
    cards = [c for t in chunk_pasted_text(text)["topics"] for c in t["cards"]]

    assert len(cards) == 2
    assert [c["title"] for c in cards] == ["Software Evolution", "Software Evolution"]
    assert [(c["part_number"], c["total_parts"]) for c in cards] == [(1, 2), (2, 2)]
    assert card_weight(cards[0]["content"]) >= TARGET_MAX_WEIGHT * 0.75  # first card really full


def test_consecutive_same_title_groups_are_merged_up_to_capacity():
    topic = {"id": "topic-1", "title": "SE", "order": 1, "cards": [
        _card("card-1", "card-group-1", "Requirements", _words(20, "a")),
        _card("card-2", "card-group-2", "Requirements", _words(20, "b")),
        _card("card-3", "card-group-3", "Design", _words(20, "c")),
    ]}
    packed, _ = pack_topics([topic])
    assert [(c["title"], c["total_parts"]) for c in packed[0]["cards"]] == [("Requirements", 1), ("Design", 1)]


# ---------------------------------------------------------------------------
# Simplified text is packed from what is displayed
# ---------------------------------------------------------------------------


def test_software_evolution_example_packs_into_one_simplified_card():
    packed, alias = pack_topics([_old_software_evolution_topic()], _old_enhancement())
    simplified = packed[0]["simplified_cards"]

    assert len(simplified) == 1
    card = simplified[0]
    assert card["title"] == "SOFTWARE EVOLUTION"
    assert card["enhanced"]["title"] == "SOFTWARE EVOLUTION"
    assert (card["part_number"], card["total_parts"]) == (1, 1)
    shown = " ".join(b["text"] for b in card["enhanced"]["content"])
    assert "keeps changing over time" in shown and "evolution diagram shows" in shown
    assert shown.count("evolution diagram shows") == 1
    assert alias == {"card-group-9": "card-group-8"}

    # the original text is still paginated on its own capacity, titled correctly
    assert all(c["title"] == "SOFTWARE EVOLUTION" for c in packed[0]["cards"])
    assert not any("CONT" in c["title"] for c in packed[0]["cards"] + simplified)


def test_simplified_text_that_fits_is_not_split_into_parts():
    long_parts = [_card(f"card-{i}", "card-group-1", "Topic", _words(70, f"x{i}"), i, 3) for i in (1, 2, 3)]
    topic = {"id": "topic-1", "title": "T", "order": 1, "cards": long_parts}
    enhancement = {"card-group-1": {
        "title": "Topic", "explanation": "A short simplified summary that easily fits on one card.",
        "key_terms": [], "example": None,
        # what older code stored: the same paragraph once per original part
        "parts": [[{"type": "paragraph", "text": "A short simplified summary that easily fits on one card."}]] * 3,
        "total_parts": 3,
    }}
    packed, _ = pack_topics([topic], enhancement)

    assert len(packed[0]["cards"]) == 3  # the original still needs three cards
    simplified = packed[0]["simplified_cards"]
    assert len(simplified) == 1
    assert (simplified[0]["part_number"], simplified[0]["total_parts"]) == (1, 1)


def test_long_simplified_text_is_split_with_each_part_showing_only_its_slice():
    sentences = " ".join(f"Sentence {i} explains one more idea about the subject in plain words." for i in range(20))
    topic = {"id": "topic-1", "title": "T", "order": 1, "cards": [_card("card-1", "g1", "Topic", _words(200, "o"))]}
    enhancement = {"g1": {"title": "Topic", "explanation": sentences, "key_terms": [], "example": None,
                          "parts": [], "total_parts": 1}}
    simplified = pack_topics([topic], enhancement)[0][0]["simplified_cards"]

    assert len(simplified) > 1
    shown = [" ".join(b["text"] for b in c["enhanced"]["content"]) for c in simplified]
    assert len(set(shown)) == len(shown)  # no part repeats another
    assert " ".join(shown) == sentences  # together they are exactly the text, once
    assert [c["part_number"] for c in simplified] == list(range(1, len(simplified) + 1))


# ---------------------------------------------------------------------------
# No duplicated content, progress follows merged groups
# ---------------------------------------------------------------------------


def test_no_two_consecutive_cards_have_identical_body_text():
    same = _words(20, "same")
    cards = [_card("card-1", "g1", "A", same, 1, 3), _card("card-2", "g1", "A", same, 2, 3),
             _card("card-3", "g1", "A", same, 3, 3), _card("card-4", "g2", "B", _words(20, "other"))]
    topic = {"id": "topic-1", "title": "T", "order": 1, "cards": cards}

    assert [c["id"] for c in drop_identical_neighbours(cards)] == ["card-1", "card-4"]

    packed, _ = pack_topics([topic])
    for card_list in (packed[0]["cards"],):
        bodies = [_body(c) for c in card_list]
        assert all(a != b for a, b in zip(bodies, bodies[1:]))
        a_cards = [c for c in card_list if c["group_id"] == "g1"]
        assert [(c["part_number"], c["total_parts"]) for c in a_cards] == [(1, 1)]

    simplified = pack_topics([_old_software_evolution_topic()], _old_enhancement())[0][0]["simplified_cards"]
    bodies = [_body(c) for c in simplified]
    assert all(a != b for a, b in zip(bodies, bodies[1:]))


def test_progress_of_a_merged_group_follows_it():
    progress = {
        "card-group-8": {"status": None, "saved": False},
        "card-group-9": {"status": "confused", "saved": True},
    }
    merged = _progress_with_aliases(progress, {"card-group-9": "card-group-8"})
    assert merged == {"card-group-8": {"status": "confused", "saved": True}}

    # the group's own mark wins over the merged one's
    progress["card-group-8"]["status"] = "got_it"
    assert _progress_with_aliases(progress, {"card-group-9": "card-group-8"})["card-group-8"]["status"] == "got_it"


def test_documents_without_simplification_have_no_simplified_cards():
    packed, alias = pack_topics([_old_software_evolution_topic()])
    assert packed[0]["simplified_cards"] is None
    assert alias == {"card-group-9": "card-group-8"}


def test_content_just_over_capacity_stays_on_one_card():
    # the real Software Evolution case: 30 + 51 = 81 against a capacity of 80
    topic = {"id": "topic-1", "title": "T", "order": 1, "cards": [
        _card("card-1", "g1", "SOFTWARE EVOLUTION", _words(30, "a")),
        _card("card-2", "g2", "CONT...", _words(51, "b")),
    ]}
    packed, _ = pack_topics([topic])
    assert [(c["title"], c["total_parts"]) for c in packed[0]["cards"]] == [("SOFTWARE EVOLUTION", 1)]
