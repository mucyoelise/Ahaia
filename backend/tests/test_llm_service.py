import json

from llm import service


class FakeProvider:
    """A provider test double — returns canned responses in order, raising if
    the response itself is an exception. Lets us test validation/retry logic
    with zero real network calls."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def complete_json(self, system_prompt, user_prompt):
        self.calls += 1
        response = self.responses[min(self.calls - 1, len(self.responses) - 1)]
        if isinstance(response, Exception):
            raise response
        return response


def make_topic():
    return {
        "id": "topic-1",
        "title": "Cell Biology",
        "cards": [
            {
                "id": "card-1",
                "group_id": "group-1",
                "title": "Organelles",
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "content": [
                    {"type": "paragraph", "text": "The mitochondria is the powerhouse of the cell and makes energy."},
                ],
            },
            {
                "id": "card-2",
                "group_id": "group-2",
                "title": "Membranes (continued)",
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "content": [
                    {"type": "paragraph", "text": "The cell membrane controls what enters and leaves the cell."},
                ],
            },
        ],
    }


def valid_response_json():
    return json.dumps(
        {
            "cards": [
                {
                    "card_index": 0,
                    "title": "Organelles",
                    "explanation": "Mitochondria make energy for the cell.",
                    "key_terms": [{"term": "mitochondria", "definition": "the part that makes energy"}],
                    "example": "Like a power plant for a city.",
                },
                {
                    "card_index": 1,
                    "title": "Membranes made simple",
                    "explanation": "The cell membrane controls what enters and leaves the cell.",
                    "key_terms": [],
                    "example": None,
                },
            ],
            "quick_check": [
                {
                    "question": "What do mitochondria do?",
                    "options": ["Make energy", "Store water", "Make sound", "Grow hair"],
                    "correct_index": 0,
                    "explanation": "Mitochondria produce energy for the cell.",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "What controls what enters and leaves the cell?",
                    "options": ["The nucleus", "The cell membrane", "A ribosome", "DNA"],
                    "correct_index": 1,
                    "explanation": "The cell membrane acts as the barrier.",
                    "card_index": 1,
                    "other_options_are_clearly_wrong": True,
                },
            ],
        }
    )


# ---------------------------------------------------------------------------
# Valid response
# ---------------------------------------------------------------------------


def test_enhance_topic_valid_response_is_used_as_is():
    provider = FakeProvider([valid_response_json()])
    result = service.enhance_topic(provider, make_topic())

    assert provider.calls == 1
    assert set(result["cards"].keys()) == {"group-1", "group-2"}
    assert result["cards"]["group-1"]["explanation"] == "Mitochondria make energy for the cell."
    assert result["cards"]["group-1"]["key_terms"] == [{"term": "mitochondria", "definition": "the part that makes energy"}]
    assert result["cards"]["group-1"]["example"] == "Like a power plant for a city."
    assert len(result["quick_check"]) == 2


def test_enhanced_explanation_is_paginated_into_parts():
    provider = FakeProvider([valid_response_json()])
    result = service.enhance_topic(provider, make_topic())

    assert "parts" in result["cards"]["group-1"]
    assert result["cards"]["group-1"]["total_parts"] == len(result["cards"]["group-1"]["parts"])
    assert result["cards"]["group-1"]["parts"][0][0]["type"] == "paragraph"


# ---------------------------------------------------------------------------
# Title rule enforced in code, regardless of what the LLM suggests
# ---------------------------------------------------------------------------


def test_title_kept_unless_fallback_or_awkward():
    provider = FakeProvider([valid_response_json()])
    result = service.enhance_topic(provider, make_topic())

    # group-1's title_source is "heading" and the title isn't awkward -> kept verbatim
    # even though the fake LLM suggested a different title for it.
    assert result["cards"]["group-1"]["title"] == "Organelles"
    # group-2's original title contains "(continued)" -> awkward -> LLM's title wins.
    assert result["cards"]["group-2"]["title"] == "Membranes made simple"


def test_generated_fallback_title_is_replaced():
    topic = make_topic()
    topic["cards"][0]["title_source"] = "generated_fallback"
    provider = FakeProvider([valid_response_json()])
    result = service.enhance_topic(provider, topic)

    assert result["cards"]["group-1"]["title"] == "Organelles"  # LLM's suggestion for card 0


# ---------------------------------------------------------------------------
# Invalid JSON / missing fields / too-long output
# ---------------------------------------------------------------------------


def test_invalid_json_triggers_one_retry_then_succeeds():
    provider = FakeProvider(["not json at all", valid_response_json()])
    result = service.enhance_topic(provider, make_topic())

    assert provider.calls == 2
    assert "group-1" in result["cards"]


def test_invalid_json_on_both_attempts_falls_back_to_original():
    provider = FakeProvider(["not json", "{also not json"])
    result = service.enhance_topic(provider, make_topic())

    assert provider.calls == 2
    assert result["cards"] == {}  # nothing enhanced — caller keeps the original cards
    assert result["quick_check"] == []


def test_missing_explanation_field_drops_just_that_card():
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles"},  # missing "explanation"
                {
                    "card_index": 1,
                    "title": "Membranes",
                    "explanation": "The cell membrane controls what enters and leaves the cell.",
                    "key_terms": [],
                    "example": None,
                },
            ],
            "quick_check": [],
        }
    )
    provider = FakeProvider([response, response])  # same bad response on retry too
    result = service.enhance_topic(provider, make_topic())

    assert "group-1" not in result["cards"]  # the malformed card never made it in
    assert "group-2" in result["cards"]  # one bad card never breaks the others


def test_explanation_much_longer_than_original_is_rejected():
    long_explanation = " ".join(["word"] * 200)  # original card is ~12 words
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles", "explanation": long_explanation, "key_terms": [], "example": None},
                {
                    "card_index": 1,
                    "title": "Membranes",
                    "explanation": "The cell membrane controls what enters and leaves the cell.",
                    "key_terms": [],
                    "example": None,
                },
            ],
            "quick_check": [],
        }
    )
    provider = FakeProvider([response, response])
    result = service.enhance_topic(provider, make_topic())

    assert "group-1" not in result["cards"]  # too long -> rejected
    assert "group-2" in result["cards"]


def test_hallucinated_key_term_not_in_source_is_filtered_out():
    response = json.dumps(
        {
            "cards": [
                {
                    "card_index": 0,
                    "title": "Organelles",
                    "explanation": "Mitochondria make energy for the cell.",
                    "key_terms": [
                        {"term": "mitochondria", "definition": "makes energy"},
                        {"term": "ribosome", "definition": "not actually in this card's source text"},
                    ],
                    "example": None,
                },
                {
                    "card_index": 1,
                    "title": "Membranes",
                    "explanation": "The cell membrane controls what enters and leaves the cell.",
                    "key_terms": [],
                    "example": None,
                },
            ],
            "quick_check": [],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    terms = [t["term"] for t in result["cards"]["group-1"]["key_terms"]]
    assert terms == ["mitochondria"]
    assert "ribosome" not in terms


# ---------------------------------------------------------------------------
# Quick-check validation
# ---------------------------------------------------------------------------


def test_quick_check_with_bad_entries_filters_and_keeps_good_ones():
    response = json.dumps(
        {
            "cards": [
                {
                    "card_index": 0,
                    "title": "Organelles",
                    "explanation": "Mitochondria make energy for the cell.",
                    "key_terms": [],
                    "example": None,
                },
            ],
            "quick_check": [
                {
                    "question": "Good question?",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "explanation": "A is right.",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "Bad: out of range index",
                    "options": ["A", "B"],
                    "correct_index": 5,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "Bad: one option only",
                    "options": ["A"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "Bad: missing explanation",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "Bad: self-check is false",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": False,
                },
                {
                    "question": "Bad: self-check missing entirely",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                },
                {
                    "question": "Bad: why is this important to the cell overall?",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                "not even a dict",
            ],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    assert len(result["quick_check"]) == 1
    assert result["quick_check"][0]["question"] == "Good question?"
    assert result["quick_check"][0]["group_id"] == "group-1"


def test_quick_check_question_without_self_check_field_is_dropped():
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles", "explanation": "Mitochondria make energy for the cell.", "key_terms": [], "example": None},
            ],
            "quick_check": [
                {"question": "What do mitochondria do?", "options": ["Make energy", "Store water"], "correct_index": 0, "explanation": "x", "card_index": 0},
            ],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    assert result["quick_check"] == []


def test_quick_check_question_with_self_check_false_is_dropped():
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles", "explanation": "Mitochondria make energy for the cell.", "key_terms": [], "example": None},
            ],
            "quick_check": [
                {
                    "question": "What do mitochondria do?",
                    "options": ["Make energy", "Store water"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": False,
                },
            ],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    assert result["quick_check"] == []


def test_vague_why_important_question_dropped_even_if_self_check_claims_true():
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles", "explanation": "Mitochondria make energy for the cell.", "key_terms": [], "example": None},
            ],
            "quick_check": [
                {
                    "question": "Why is the mitochondria important?",
                    "options": ["It makes energy", "It stores water"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "What is the significance of mitochondria in the cell?",
                    "options": ["Energy production", "Water storage"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
            ],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    assert result["quick_check"] == []


def test_quick_check_falls_back_to_fewer_than_max_when_some_questions_fail_validation():
    response = json.dumps(
        {
            "cards": [
                {"card_index": 0, "title": "Organelles", "explanation": "Mitochondria make energy for the cell.", "key_terms": [], "example": None},
            ],
            "quick_check": [
                {
                    "question": "What do mitochondria do?",
                    "options": ["Make energy", "Store water"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "Why is the mitochondria important?",
                    "options": ["It makes energy", "It stores water"],
                    "correct_index": 0,
                    "explanation": "x",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
            ],
        }
    )
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    # Only one question survives validation — the card still shows up with
    # "what's left" rather than being padded or discarded entirely.
    assert len(result["quick_check"]) == 1
    assert result["quick_check"][0]["question"] == "What do mitochondria do?"


def test_quick_check_capped_at_three_questions():
    cards_entry = {
        "card_index": 0,
        "title": "Organelles",
        "explanation": "Mitochondria make energy for the cell.",
        "key_terms": [],
        "example": None,
    }
    question = {
        "question": "Q?",
        "options": ["A", "B"],
        "correct_index": 0,
        "explanation": "x",
        "card_index": 0,
        "other_options_are_clearly_wrong": True,
    }
    response = json.dumps({"cards": [cards_entry], "quick_check": [question] * 5})
    provider = FakeProvider([response])
    result = service.enhance_topic(provider, make_topic())

    assert len(result["quick_check"]) == 3


# ---------------------------------------------------------------------------
# explain_simpler
# ---------------------------------------------------------------------------


def test_explain_simpler_valid_response():
    provider = FakeProvider(
        [json.dumps({"simple_explanation": "It makes energy.", "analogy": "Like a battery.", "main_idea": "Mitochondria power the cell."})]
    )
    result = service.explain_simpler(provider, "Organelles", "Mitochondria make energy.", level=1)

    assert result["simple_explanation"] == "It makes energy."
    assert result["analogy"] == "Like a battery."
    assert result["main_idea"] == "Mitochondria power the cell."


def test_explain_simpler_invalid_json_retries_once_then_gives_up():
    provider = FakeProvider(["nope", "still nope"])
    result = service.explain_simpler(provider, "Organelles", "Mitochondria make energy.", level=1)

    assert provider.calls == 2
    assert result is None


def test_explain_simpler_missing_main_idea_is_invalid():
    provider = FakeProvider([json.dumps({"simple_explanation": "It makes energy.", "analogy": "Like a battery."})] * 2)
    result = service.explain_simpler(provider, "Organelles", "Mitochondria make energy.", level=1)

    assert result is None


# ---------------------------------------------------------------------------
# Source grounding: a well-formed explanation must still be about its own card
# ---------------------------------------------------------------------------

PHOTOSYNTHESIS_SOURCE = (
    "Photosynthesis is the process by which plants convert light energy into chemical energy. "
    "Plants use sunlight, water, and carbon dioxide to produce glucose and oxygen. This reaction "
    "takes place mainly in the leaves, inside structures called chloroplasts."
)
ON_TOPIC_EXPLANATION = (
    "Photosynthesis is how plants turn light energy into chemical energy. They use sunlight, water "
    "and carbon dioxide (a gas in the air) to make glucose (a type of sugar) and oxygen, mostly inside "
    "the chloroplasts of their leaves."
)
# Fluent, confident, correctly shaped — and about a completely different card.
OFF_TOPIC_EXPLANATION = (
    "TCP uses a congestion window to limit how many segments a sender has in flight. During slow start "
    "the window doubles every round trip until it reaches a threshold, then grows linearly."
)


class RecordingProvider(FakeProvider):
    def __init__(self, responses):
        super().__init__(responses)
        self.user_prompts = []

    def complete_json(self, system_prompt, user_prompt):
        self.user_prompts.append(user_prompt)
        return super().complete_json(system_prompt, user_prompt)


def make_grounding_topic():
    return {
        "id": "topic-1",
        "title": "Photosynthesis",
        "cards": [
            {
                "id": "card-1",
                "group_id": "group-1",
                "title": "What Photosynthesis Is",
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "content": [{"type": "paragraph", "text": PHOTOSYNTHESIS_SOURCE}],
            },
            {
                "id": "card-2",
                "group_id": "group-2",
                "title": "Membranes",
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "content": [{"type": "paragraph", "text": "The cell membrane controls what enters and leaves the cell."}],
            },
        ],
    }


def grounding_response(card0_explanation, include_card1=True):
    cards = [{"card_index": 0, "title": "What Photosynthesis Is", "explanation": card0_explanation, "key_terms": [], "example": None}]
    if include_card1:
        cards.append(
            {
                "card_index": 1,
                "title": "Membranes",
                "explanation": "The cell membrane controls what enters and leaves the cell.",
                "key_terms": [],
                "example": None,
            }
        )
    return json.dumps(
        {
            "cards": cards,
            "quick_check": [
                {
                    "question": "What does a congestion window limit?",
                    "options": ["Segments in flight", "Leaf size", "Water", "Sugar"],
                    "correct_index": 0,
                    "explanation": "It limits unacknowledged segments.",
                    "card_index": 0,
                    "other_options_are_clearly_wrong": True,
                },
                {
                    "question": "What controls what enters and leaves the cell?",
                    "options": ["The nucleus", "The cell membrane", "A ribosome", "DNA"],
                    "correct_index": 1,
                    "explanation": "The cell membrane acts as the barrier.",
                    "card_index": 1,
                    "other_options_are_clearly_wrong": True,
                },
            ],
        }
    )


def test_overlap_is_high_for_on_topic_and_low_for_off_topic_explanations():
    assert service.explanation_source_overlap(ON_TOPIC_EXPLANATION, PHOTOSYNTHESIS_SOURCE) >= 0.8
    assert service.explanation_source_overlap(OFF_TOPIC_EXPLANATION, PHOTOSYNTHESIS_SOURCE) < 0.1


def test_bracketed_jargon_definitions_do_not_count_against_overlap():
    with_long_definitions = (
        "Plants use sunlight (the light that comes from our nearest star, travelling through space), "
        "water and carbon dioxide (an invisible gas animals breathe out) to produce glucose and oxygen."
    )
    assert service.explanation_source_overlap(with_long_definitions, PHOTOSYNTHESIS_SOURCE) == 1.0


def test_overlap_tolerates_simple_word_form_changes():
    # "converts"/"produces"/"structure" vs the source's "convert"/"produce"/"structures".
    explanation = "A plant converts light energy and produces glucose inside a structure in each leaf."
    assert service.explanation_source_overlap(explanation, PHOTOSYNTHESIS_SOURCE) >= 0.8


def test_overlap_is_not_judged_for_very_short_explanations():
    assert service.explanation_source_overlap("Cells make energy.", PHOTOSYNTHESIS_SOURCE) is None


def test_off_topic_explanation_is_rejected_after_one_retry_and_original_card_kept(caplog):
    provider = RecordingProvider([grounding_response(OFF_TOPIC_EXPLANATION), grounding_response(OFF_TOPIC_EXPLANATION, include_card1=False)])
    before = service.get_grounding_stats()

    with caplog.at_level("WARNING", logger="llm.service"):
        result = service.enhance_topic(provider, make_grounding_topic())

    assert provider.calls == 2  # the original request + exactly one retry
    assert "group-1" not in result["cards"]  # dropped -> the player shows the original card
    assert "group-2" in result["cards"]  # the grounded card is unaffected
    # The quick-check question written for the rejected card goes too.
    assert [q["group_id"] for q in result["quick_check"]] == ["group-2"]

    after = service.get_grounding_stats()
    assert after["low_overlap"] - before["low_overlap"] == 1
    assert after["rejected"] - before["rejected"] == 1
    assert any("What Photosynthesis Is" in r.getMessage() and "kept the original card" in r.getMessage() for r in caplog.records)


def test_retry_only_resends_the_off_topic_card_and_uses_a_grounded_replacement():
    provider = RecordingProvider([grounding_response(OFF_TOPIC_EXPLANATION), grounding_response(ON_TOPIC_EXPLANATION, include_card1=False)])
    result = service.enhance_topic(provider, make_grounding_topic())

    assert provider.calls == 2
    retry_prompt = provider.user_prompts[1]
    assert "What Photosynthesis Is" in retry_prompt
    assert "cell membrane" not in retry_prompt  # the already-good card isn't paid for twice
    assert result["cards"]["group-1"]["explanation"] == ON_TOPIC_EXPLANATION
    assert "group-2" in result["cards"]


def test_grounded_explanations_need_no_retry():
    provider = RecordingProvider([grounding_response(ON_TOPIC_EXPLANATION)])
    result = service.enhance_topic(provider, make_grounding_topic())

    assert provider.calls == 1
    assert set(result["cards"]) == {"group-1", "group-2"}


def test_failed_grounding_retry_call_falls_back_without_raising():
    from llm.errors import ProviderRequestError

    provider = RecordingProvider([grounding_response(OFF_TOPIC_EXPLANATION), ProviderRequestError("boom")])
    result = service.enhance_topic(provider, make_grounding_topic())

    assert "group-1" not in result["cards"]
    assert "group-2" in result["cards"]
