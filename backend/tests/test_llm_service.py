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
