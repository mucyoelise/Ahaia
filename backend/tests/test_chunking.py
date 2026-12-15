import io

import pymupdf
from pptx import Presentation
from pptx.util import Inches

from chunking import chunk_extracted, chunk_pasted_text
from chunking.pagination import paginate_card
from chunking.text_utils import split_sentences
from extraction import extract_document

# ---------------------------------------------------------------------------
# Slide deck fixtures
# ---------------------------------------------------------------------------


def _pptx_bytes(prs: Presentation) -> bytes:
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_deck_with_sections() -> bytes:
    prs = Presentation()

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Intro to Neural Networks"

    agenda = prs.slides.add_slide(prs.slide_layouts[1])
    agenda.shapes.title.text = "Agenda"
    agenda.placeholders[1].text_frame.text = "Overview of today's talk"

    section1 = prs.slides.add_slide(prs.slide_layouts[5])
    section1.shapes.title.text = "Section 1: Basics"

    neurons = prs.slides.add_slide(prs.slide_layouts[1])
    neurons.shapes.title.text = "Neurons"
    neurons.placeholders[1].text_frame.text = "A neuron receives input and produces output"

    neurons_cont = prs.slides.add_slide(prs.slide_layouts[1])
    neurons_cont.shapes.title.text = "Neurons (cont.)"
    neurons_cont.placeholders[1].text_frame.text = "Weights determine signal strength"

    section2 = prs.slides.add_slide(prs.slide_layouts[5])
    section2.shapes.title.text = "Section 2: Training"

    untitled = prs.slides.add_slide(prs.slide_layouts[6])
    textbox = untitled.shapes.add_textbox(0, 0, 100, 100)
    textbox.text_frame.text = "Gradient descent updates weights iteratively over many steps"

    thanks = prs.slides.add_slide(prs.slide_layouts[0])
    thanks.shapes.title.text = "Thank You!"

    return _pptx_bytes(prs)


def build_deck_without_sections() -> bytes:
    prs = Presentation()

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Study Skills"

    tips = prs.slides.add_slide(prs.slide_layouts[1])
    tips.shapes.title.text = "Active Recall"
    tips.placeholders[1].text_frame.text = "Testing yourself beats re-reading notes"

    tips2 = prs.slides.add_slide(prs.slide_layouts[1])
    tips2.shapes.title.text = "Spaced Repetition"
    tips2.placeholders[1].text_frame.text = "Review material at increasing intervals"

    return _pptx_bytes(prs)


# ---------------------------------------------------------------------------
# Slide chunking
# ---------------------------------------------------------------------------


def test_slide_deck_with_sections_produces_topic_boundaries():
    extracted = extract_document(build_deck_with_sections(), "nn.pptx")
    result = chunk_extracted(extracted)

    topic_titles = [t["title"] for t in result["topics"]]
    assert topic_titles == ["Section 1: Basics", "Section 2: Training"]


def test_deck_without_sections_uses_single_document_topic():
    extracted = extract_document(build_deck_without_sections(), "study.pptx")
    result = chunk_extracted(extracted)

    assert len(result["topics"]) == 1
    assert result["topics"][0]["title"] == "Study Skills"
    card_titles = [c["title"] for c in result["topics"][0]["cards"]]
    assert card_titles == ["Active Recall", "Spaced Repetition"]


def test_same_title_cont_slides_merge_into_one_card():
    extracted = extract_document(build_deck_with_sections(), "nn.pptx")
    result = chunk_extracted(extracted)

    basics_cards = result["topics"][0]["cards"]
    assert len(basics_cards) == 1
    assert basics_cards[0]["title"] == "Neurons"
    bullet_texts = [b["text"] for b in basics_cards[0]["content"] if b["type"] == "list_item"]
    assert bullet_texts == [
        "A neuron receives input and produces output",
        "Weights determine signal strength",
    ]


def test_thank_you_and_agenda_slides_are_skipped():
    extracted = extract_document(build_deck_with_sections(), "nn.pptx")
    result = chunk_extracted(extracted)

    all_titles = [c["title"] for t in result["topics"] for c in t["cards"]]
    assert "Thank You!" not in all_titles
    assert "Agenda" not in all_titles
    assert not any("agenda" in title.lower() or "overview" in title.lower() for title in all_titles)


def test_untitled_slide_gets_generated_fallback_title():
    extracted = extract_document(build_deck_with_sections(), "nn.pptx")
    result = chunk_extracted(extracted)

    training_cards = result["topics"][1]["cards"]
    assert len(training_cards) == 1
    assert training_cards[0]["title_source"] == "generated_fallback"
    assert training_cards[0]["title"].startswith("Gradient descent")


# ---------------------------------------------------------------------------
# Document chunking
# ---------------------------------------------------------------------------


def test_document_with_h1_h2_maps_to_topics_and_cards():
    text = (
        "# Cell Biology\n\n"
        "## Organelles\n\n"
        "Every cell contains several key organelles that carry out specific jobs for the cell, "
        "including energy production, protein synthesis, and waste processing, each handled by a "
        "dedicated structure working continuously inside the cell every single day without rest or pause.\n\n"
        "## Membranes\n\n"
        "The cell membrane controls what enters and leaves the cell at all times, acting as a "
        "selective barrier that lets nutrients in, keeps waste out, and maintains the delicate "
        "internal balance the cell depends on to function properly every single day of its life.\n"
    )
    result = chunk_pasted_text(text)

    assert len(result["topics"]) == 1
    topic = result["topics"][0]
    assert topic["title"] == "Cell Biology"
    card_titles = [c["title"] for c in topic["cards"]]
    assert card_titles == ["Organelles", "Membranes"]
    assert all(c["title_source"] == "heading" for c in topic["cards"])


def test_oversized_section_splits_into_continuation_parts_with_shared_title():
    body = "\n\n".join(
        f"This is sentence group {i} with some extra filler words to pad it out nicely for "
        "testing split behavior here today in detail."
        for i in range(1, 11)
    )
    text = f"# Doc Title\n\n## Backpropagation\n\n{body}"
    result = chunk_pasted_text(text)

    cards = result["topics"][0]["cards"]
    assert len(cards) >= 2
    # same clean title on every part — no "(part N of M)" suffix anymore
    assert all(c["title"] == "Backpropagation" for c in cards)
    assert all(c["title_source"] == "heading" for c in cards)
    assert [c["part_number"] for c in cards] == list(range(1, len(cards) + 1))
    assert all(c["total_parts"] == len(cards) for c in cards)
    assert len({c["group_id"] for c in cards}) == 1
    assert all(c["word_count"] <= 100 for c in cards)  # some headroom over the 80-word target


def test_undersized_section_merges_forward_and_keeps_next_heading_title():
    text = (
        "# Doc Title\n\n"
        "## Intro\n\n"
        "Short intro line.\n\n"
        "## Real Section\n\n"
        "This section has enough real content in it to clear the forty word minimum on its own, "
        "with a bit of extra padding added here so the total comfortably clears that bar for the test.\n"
    )
    result = chunk_pasted_text(text)

    cards = result["topics"][0]["cards"]
    assert len(cards) == 1
    assert cards[0]["title"] == "Real Section"
    assert "Short intro line." in [b["text"] for b in cards[0]["content"]]


def test_no_heading_document_uses_single_topic_and_size_based_cards():
    paras = "\n\n".join(
        f"This is paragraph number {i} with some extra filler words to pad it out nicely for "
        "testing split behavior here today."
        for i in range(1, 11)
    )
    result = chunk_pasted_text(paras)

    assert len(result["topics"]) == 1
    cards = result["topics"][0]["cards"]
    assert len(cards) >= 2
    assert all(c["title_source"] == "generated_fallback" for c in cards)
    assert all(c["word_count"] <= 150 for c in cards)


# ---------------------------------------------------------------------------
# Abbreviation-safe sentence splitting
# ---------------------------------------------------------------------------


def test_sentence_split_does_not_break_on_abbreviations_or_decimals():
    text = (
        "Dr. Smith met J. R. R. Tolkien at 3.14 pm. "
        "He discussed Fig. 2 and e.g. other topics. "
        "It was a great talk!"
    )
    sentences = split_sentences(text)
    assert sentences == [
        "Dr. Smith met J. R. R. Tolkien at 3.14 pm.",
        "He discussed Fig. 2 and e.g. other topics.",
        "It was a great talk!",
    ]


# ---------------------------------------------------------------------------
# Safety: unreadable content never becomes cards
# ---------------------------------------------------------------------------


def test_unreadable_content_raises_instead_of_producing_cards():
    from extraction import ExtractionError

    garbled = "# ���\n\n" + "".join(chr(0x2580 + (i % 20)) for i in range(400))
    try:
        chunk_pasted_text(garbled)
        raised = False
    except ExtractionError as error:
        raised = True
        assert error.code == "unreadable_content"
    assert raised


# ---------------------------------------------------------------------------
# Template-name metadata titles (Canva etc.) must never win over real content
# ---------------------------------------------------------------------------


def test_template_metadata_title_ignored_in_favor_of_title_slide():
    prs = Presentation()
    prs.core_properties.title = "Blue Modern Illustrative Computer Software Presentation"
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Software UI Design Fundamentals"
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Intro"
    slide.placeholders[1].text_frame.text = "Some real lecture content goes here for the student."

    extracted = extract_document(_pptx_bytes(prs), "deck.pptx")
    assert extracted["title"] == "Software UI Design Fundamentals"


def _untitled_slide_deck() -> Presentation:
    # A blank layout has no title placeholder at all, so `first_slide_title`
    # stays empty — this is what genuinely exercises the metadata/filename fallback.
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = "Some real lecture content goes here for the student."
    return prs


def test_template_metadata_title_ignored_falls_back_to_filename_without_title_slide():
    prs = _untitled_slide_deck()
    prs.core_properties.title = "Minimalist Business Deck Template"

    extracted = extract_document(_pptx_bytes(prs), "quarterly_review.pptx")
    assert extracted["title"] == "quarterly review"


def test_non_template_metadata_title_is_still_used_when_no_better_signal_exists():
    prs = _untitled_slide_deck()
    prs.core_properties.title = "Organic Chemistry Lecture 5"

    extracted = extract_document(_pptx_bytes(prs), "deck.pptx")
    # No title slide in this deck, so the (non-template-looking) metadata title wins
    # over a generic filename.
    assert extracted["title"] == "Organic Chemistry Lecture 5"


# ---------------------------------------------------------------------------
# Duplicate / title-echo block removal
# ---------------------------------------------------------------------------


def _build_duplicate_text_deck() -> bytes:
    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "UI Design"

    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Software UI Design"
    body = slide.placeholders[1].text_frame
    body.text = "Software UI design"  # echoes the slide title -> dropped
    for line in ["Consistency matters", "Consistency matters", "Keep it simple"]:
        p = body.add_paragraph()
        p.text = line
    return _pptx_bytes(prs)


def test_title_echo_block_is_dropped():
    extracted = extract_document(_build_duplicate_text_deck(), "deck.pptx")
    result = chunk_extracted(extracted)
    card = result["topics"][0]["cards"][0]
    texts = [b["text"] for b in card["content"] if b["type"] != "notes"]
    assert "Software UI design" not in texts
    assert "Software UI Design" not in texts


def test_exact_duplicate_block_is_dropped_keeping_first():
    extracted = extract_document(_build_duplicate_text_deck(), "deck.pptx")
    result = chunk_extracted(extracted)
    card = result["topics"][0]["cards"][0]
    texts = [b["text"] for b in card["content"] if b["type"] != "notes"]
    assert texts.count("Consistency matters") == 1
    assert "Keep it simple" in texts


# ---------------------------------------------------------------------------
# Subheading (short label) detection
# ---------------------------------------------------------------------------


def test_short_labels_become_subheadings():
    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "UI Design"

    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Software UI Design"
    body = slide.placeholders[1].text_frame
    body.text = "Definition"
    for line in [
        "Software UI design is the practice of designing interfaces that are easy to use.",
        "Goal",
        "Make the interface intuitive and accessible for every student who uses it daily.",
    ]:
        p = body.add_paragraph()
        p.text = line

    extracted = extract_document(_pptx_bytes(prs), "deck.pptx")
    result = chunk_extracted(extracted)
    card = result["topics"][0]["cards"][0]
    types_by_text = {b["text"]: b["type"] for b in card["content"] if b["type"] != "notes"}
    assert types_by_text["Definition"] == "subheading"
    assert types_by_text["Goal"] == "subheading"
    assert types_by_text[
        "Software UI design is the practice of designing interfaces that are easy to use."
    ] == "list_item"


def test_short_sentence_like_line_is_not_mistaken_for_a_subheading():
    # Ends in punctuation and isn't a short label — must stay a normal list item.
    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "UI Design"
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Software UI Design"
    body = slide.placeholders[1].text_frame
    body.text = "It works."
    p = body.add_paragraph()
    p.text = "A longer explanation follows this short sentence to give it some real content."

    extracted = extract_document(_pptx_bytes(prs), "deck.pptx")
    result = chunk_extracted(extracted)
    card = result["topics"][0]["cards"][0]
    types_by_text = {b["text"]: b["type"] for b in card["content"] if b["type"] != "notes"}
    assert types_by_text["It works."] == "list_item"


# ---------------------------------------------------------------------------
# Pagination: subheading pairing, sub-bullets, balance, sentence-safety, tables
# ---------------------------------------------------------------------------


def _long(words: int, prefix: str = "word") -> str:
    return " ".join(f"{prefix}{i}" for i in range(words)) + "."


def test_subheading_never_separated_from_its_content_across_parts():
    content = []
    for label in ["Definition", "Goal", "Example", "Key idea", "Summary"]:
        content.append({"type": "list_item", "level": 0, "text": label})
        content.append({"type": "list_item", "level": 0, "text": _long(14)})
    from chunking.blocks import detect_subheadings

    content = detect_subheadings(content)
    parts = paginate_card(content, max_weight=30)

    assert len(parts) > 1
    for part in parts:
        for i, block in enumerate(part):
            if block["type"] == "subheading":
                assert i + 1 < len(part), "a subheading landed as the last block in its part"


def test_sub_bullets_stay_with_parent_bullet_when_split():
    content = [
        {"type": "list_item", "level": 0, "text": _long(10, "a")},
        {"type": "list_item", "level": 1, "text": _long(6, "b")},
        {"type": "list_item", "level": 1, "text": _long(6, "c")},
        {"type": "list_item", "level": 0, "text": _long(10, "d")},
        {"type": "list_item", "level": 0, "text": _long(10, "e")},
    ]
    parts = paginate_card(content, max_weight=20)

    assert len(parts) > 1
    for part in parts:
        for i, block in enumerate(part):
            if block["type"] == "list_item" and block["level"] == 0 and block["text"].startswith("a0"):
                # the parent at level 0 starting with "a0..." must be followed in the
                # SAME part by both of its level-1 sub-bullets
                assert part[i + 1]["level"] == 1
                assert part[i + 2]["level"] == 1


def test_balanced_parts_have_no_tiny_leftover():
    content = [{"type": "paragraph", "text": _long(20)} for _ in range(5)]  # ~100 weight total
    parts = paginate_card(content, max_weight=30)

    weights_approx = [sum(len(b["text"].split()) for b in part) for part in parts]
    assert len(parts) >= 2
    # no part should be a tiny sliver compared to the rest
    assert min(weights_approx) >= max(weights_approx) * 0.3


def test_split_never_breaks_mid_sentence_even_with_abbreviations():
    text = (
        "Dr. Smith studies J. R. R. Tolkien at 3.14 scale models. "
        "He also covers Fig. 2 and e.g. other diagrams in detail during lecture. "
        "Students find this fascinating and take many notes about it every single week. "
        "The final exam will cover all of this material in careful depth and detail."
    )
    content = [{"type": "paragraph", "text": text}]
    parts = paginate_card(content, max_weight=20)

    assert len(parts) > 1
    for part in parts:
        for block in part:
            stripped = block["text"].strip()
            assert stripped[-1] in ".!?", f"part did not end on a real sentence boundary: {stripped!r}"
            assert "Dr." not in stripped or "Dr. Smith" in stripped  # never split right after "Dr."


def test_oversized_table_splits_by_rows_and_repeats_header():
    header = ["Term", "Definition"]
    rows = [header] + [[f"term{i}", _long(8)] for i in range(10)]
    content = [{"type": "table", "rows": rows}]
    parts = paginate_card(content, max_weight=30)

    assert len(parts) > 1
    for part in parts:
        table_block = part[0]
        assert table_block["type"] == "table"
        assert table_block["rows"][0] == header


# ---------------------------------------------------------------------------
# Realistic Canva-style deck end to end
# ---------------------------------------------------------------------------


def _build_canva_style_deck() -> bytes:
    prs = Presentation()
    prs.core_properties.title = "Blue Modern Illustrative Computer Software Presentation"

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Software UI Design Fundamentals"

    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Software UI Design"
    body = slide.placeholders[1].text_frame
    body.text = "Software UI design"  # title-echo duplicate text box

    lines = [
        "Definition",
        "Software UI design is the practice of designing interfaces that are easy and "
        "pleasant for people to use every day.",
        "Goal",
        "Make the interface intuitive, accessible, and visually consistent across every "
        "device a student might use.",
        "Example",
        "A mobile banking app that uses large buttons and clear icons for every single "
        "important action a user takes.",
        "Consistency matters",
        "Consistency matters",
        "Key idea",
        "Good UI design reduces the amount of thinking a user has to do before they can "
        "act, which builds trust over time.",
    ]
    for line in lines:
        p = body.add_paragraph()
        p.text = line

    extra_box = slide.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(1))
    extra_box.text_frame.text = "Software UI Design"

    thanks = prs.slides.add_slide(prs.slide_layouts[0])
    thanks.shapes.title.text = "Thank You!"

    return _pptx_bytes(prs)


def test_canva_style_deck_end_to_end():
    extracted = extract_document(_build_canva_style_deck(), "ui_design.pptx")
    assert extracted["title"] == "Software UI Design Fundamentals"  # not the template metadata

    result = chunk_extracted(extracted)
    cards = result["topics"][0]["cards"]

    assert len(cards) >= 2  # content was long enough to need continuation parts
    assert all(c["title"] == "Software UI Design" for c in cards)
    assert len({c["group_id"] for c in cards}) == 1
    assert [c["part_number"] for c in cards] == list(range(1, len(cards) + 1))
    assert all(c["total_parts"] == len(cards) for c in cards)

    all_texts = [b["text"] for c in cards for b in c["content"] if b["type"] != "notes"]
    assert all_texts.count("Software UI design") == 0  # title-echo dropped everywhere
    assert all_texts.count("Consistency matters") == 1  # exact duplicate collapsed

    all_types = [b["type"] for c in cards for b in c["content"]]
    assert "subheading" in all_types

    # no subheading was left dangling alone at the end of a part
    for c in cards:
        for i, block in enumerate(c["content"]):
            if block["type"] == "subheading":
                assert i + 1 < len(c["content"])


def test_parts_are_filled_before_continuing():
    # 4 paragraphs of 20 words = 80 weight with a 50 limit: the first part must be
    # filled (40) rather than balanced into thin halves, and nothing is lost.
    content = [{"type": "paragraph", "text": _long(20, c)} for c in "abcd"]
    parts = paginate_card(content, max_weight=50)

    weights = [sum(len(b["text"].split()) for b in part) for part in parts]
    assert weights[0] == 40
    assert sum(weights) == 80


def test_slightly_oversized_card_does_not_leave_a_sliver():
    # 52 weight with a 50 limit: folding a 2-word sliver into one card beats a
    # near-empty continuation card.
    content = [{"type": "paragraph", "text": _long(25, "a")},
               {"type": "paragraph", "text": _long(25, "b")},
               {"type": "paragraph", "text": "Short tail."}]
    parts = paginate_card(content, max_weight=50)
    assert len(parts) == 1


# ---------------------------------------------------------------------------
# Continuation markers ("CONT...", "Topic (cont.)") and tiny continuation parts
# ---------------------------------------------------------------------------

from chunking.continuation import split_continuation  # noqa: E402


def _deck(slides: list) -> bytes:
    """slides: list of (title, [body lines]); a title slide is added first."""
    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Software Engineering"
    for title, lines in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        frame = slide.placeholders[1].text_frame
        frame.text = lines[0]
        for line in lines[1:]:
            frame.add_paragraph().text = line
    return _pptx_bytes(prs)


def _all_cards(result: dict) -> list:
    return [card for topic in result["topics"] for card in topic["cards"]]


def test_continuation_marker_variants_are_recognised():
    bare = ["CONT...", "cont", "Cont.", "cont…", "(cont.)", "(Continued)", "continued",
            "Contd", "contd.", "con't", "Con’t", "[cont...]", "- cont -"]
    for title in bare:
        assert split_continuation(title) == ("", True), title

    assert split_continuation("Software Paradigms (cont.)") == ("Software Paradigms", True)
    assert split_continuation("Software Paradigms cont...") == ("Software Paradigms", True)
    assert split_continuation("Software Paradigms - Continued") == ("Software Paradigms", True)
    assert split_continuation("Software Paradigms (contd)") == ("Software Paradigms", True)

    # words that merely start with "cont" are real titles
    for title in ["Course Content", "Contents of a Process", "Control Flow", "Context"]:
        assert split_continuation(title) == (title, False), title


def test_bare_cont_slide_merges_into_half_full_previous_card():
    deck = _deck([
        ("SOFTWARE PARADIGMS", [
            "A software paradigm is a model that describes the approach taken to develop "
            "software, covering the methods, tools and processes a team follows."
        ]),
        ("CONT...", ["The diagram bellow shows the categories involved:"]),
    ])
    result = chunk_extracted(extract_document(deck, "se.pptx"))
    cards = _all_cards(result)

    assert len(cards) == 1
    assert cards[0]["title"] == "SOFTWARE PARADIGMS"
    assert cards[0]["total_parts"] == 1
    texts = [b.get("text", "") for b in cards[0]["content"]]
    assert texts[-1] == "The diagram bellow shows the categories involved:"
    assert not any("CONT" in c["title"].upper() for c in cards)


def test_cont_suffix_slide_after_full_slide_becomes_continuation_card():
    full_lines = [_long(14, c) for c in "abcde"]  # 5 bullets x (14 + 4) = 90 weight: full
    more_lines = [_long(14, c) for c in "fgh"]  # 54 weight: too much to squeeze in
    deck = _deck([("Topic", full_lines), ("Topic (cont.)", more_lines)])
    result = chunk_extracted(extract_document(deck, "t.pptx"))
    cards = _all_cards(result)

    assert len(cards) >= 2
    assert all(card["title"] == "Topic" for card in cards)
    assert len({card["group_id"] for card in cards}) == 1
    assert [c["part_number"] for c in cards] == list(range(1, len(cards) + 1))
    assert all(c["total_parts"] == len(cards) for c in cards)
    # the first card is really full before continuing
    from chunking.blocks import TARGET_MAX_WEIGHT, card_weight
    assert card_weight(cards[0]["content"]) >= TARGET_MAX_WEIGHT * 0.75


def test_bare_cont_slide_with_nothing_before_it_gets_a_real_title():
    deck = _deck([("Cont...", ["Requirements are gathered from stakeholders through interviews"])])
    cards = _all_cards(chunk_extracted(extract_document(deck, "x.pptx")))
    assert len(cards) == 1
    assert "cont" not in cards[0]["title"].lower()


def test_cont_heading_in_a_document_continues_the_previous_section():
    text = (
        "# Software Engineering\n\n"
        "## Software Paradigms\n\n"
        "A software paradigm describes the approach taken to build software, the methods and tools.\n\n"
        "## CONT...\n\n"
        "The diagram below shows the categories involved:\n"
    )
    cards = _all_cards(chunk_pasted_text(text))
    assert [c["title"] for c in cards] == ["Software Paradigms"]


def test_pagination_never_leaves_one_short_line_on_its_own_card():
    # a short line after content that already fills the card
    content = [{"type": "paragraph", "text": _long(14, "a")},
               {"type": "paragraph", "text": _long(14, "b")},
               {"type": "paragraph", "text": "A short closing remark."}]
    assert len(paginate_card(content, max_weight=30)) == 1

    # even when the card before it is one unsplittable block that is already full
    content = [{"type": "paragraph", "text": _long(30, "a")},
               {"type": "paragraph", "text": "A short closing remark."}]
    assert len(paginate_card(content, max_weight=30)) == 1

    # a short line before an unsplittable block is not stranded either
    content = [{"type": "paragraph", "text": "Short intro line."},
               {"type": "paragraph", "text": _long(30, "a")}]
    assert len(paginate_card(content, max_weight=30)) == 1


def test_pagination_has_no_tiny_continuation_parts_across_many_shapes():
    max_weight = 40
    for n_long in range(1, 7):
        for long_words in (8, 15, 22, 35):
            for tail_words in (2, 5, 9):
                content = [{"type": "paragraph", "text": _long(long_words, f"p{i}x")} for i in range(n_long)]
                content.append({"type": "paragraph", "text": _long(tail_words, "t")})
                parts = paginate_card(content, max_weight=max_weight)
                if len(parts) == 1:
                    continue
                for part in parts:
                    words = sum(len(b["text"].split()) for b in part)
                    assert not (len(part) == 1 and words <= 16), (n_long, long_words, tail_words, parts)
                    assert words >= max_weight * 0.2, (n_long, long_words, tail_words, words)


def test_figure_reference_line_stays_with_text_before_it():
    content = [{"type": "paragraph", "text": _long(26, "a")},
               {"type": "paragraph", "text": "The diagram below shows the categories involved:"},
               ]
    parts = paginate_card(content, max_weight=30)
    assert len(parts) == 1

    # a colon lead-in is kept with what it introduces, not left at the end of a part
    content = [{"type": "paragraph", "text": _long(20, "a")},
               {"type": "paragraph", "text": "The main categories are:"},
               {"type": "list_item", "level": 0, "text": _long(12, "b")},
               {"type": "list_item", "level": 0, "text": _long(12, "c")}]
    parts = paginate_card(content, max_weight=30)
    for part in parts:
        assert not part[-1]["text"].endswith(":"), parts


def test_landscape_pdf_deck_becomes_cards():
    # A deck exported to PDF is laid out as slides, but its blocks carry page
    # numbers and paragraphs; they used to be dropped, leaving no cards at all.
    pdf = pymupdf.open()
    for title, lines in [
        ("Biology 101", ["Intro lecture"]),
        ("Photosynthesis", ["Plants convert light energy into chemical energy.", "• It happens in the chloroplast"]),
        ("Photosynthesis (cont.)", ["Oxygen is released as a by-product."]),
        ("Respiration", ["Cells release energy from glucose."]),
    ]:
        page = pdf.new_page(width=960, height=540)
        page.insert_text((50, 80), title, fontsize=32)
        for index, line in enumerate(lines):
            page.insert_text((50, 150 + index * 50), line, fontsize=16)

    extracted = extract_document(pdf.tobytes(), "deck.pdf")
    assert extracted["layout"] == "slides"
    cards = [card for topic in chunk_extracted(extracted)["topics"] for card in topic["cards"]]

    assert [card["title"] for card in cards] == ["Photosynthesis", "Respiration"]
    assert [card["source"] for card in cards] == [{"page": 2}, {"page": 4}]
    assert [block["text"] for block in cards[0]["content"]] == [
        "Plants convert light energy into chemical energy.",
        "It happens in the chloroplast",
        "Oxygen is released as a by-product.",
    ]
