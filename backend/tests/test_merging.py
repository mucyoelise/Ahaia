"""Small neighbouring cards of a topic are shown as one card (chunking/merging.py)."""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import documents_store as docstore  # noqa: E402
from chunking import chunk_pasted_text  # noqa: E402
from chunking.blocks import TARGET_MAX_WEIGHT  # noqa: E402
from chunking.merging import merge_plan, section_weight, titled_weight  # noqa: E402
from chunking.packing import pack_topics  # noqa: E402
from tests.test_documents_persistence import _auth, _register, client, flask_app_module  # noqa: E402,F401
from tests.test_packing import _card, _words  # noqa: E402


def _topic(*weights, topic_id="t1"):
    """One card per weight; paragraphs weigh their word count."""
    return {"id": topic_id, "title": "T", "order": 1, "cards": [
        _card(f"c{i}", f"{topic_id}-g{i}", f"Title {i}", _words(weight, f"w{i}x"))
        for i, weight in enumerate(weights, start=1)
    ]}


def _plan(topic, enhancement=None, key="cards"):
    return merge_plan(pack_topics([topic], enhancement)[0][0])[key]


def _ai(text, **extra):
    return {"title": "AI", "explanation": text, "key_terms": [], "example": None, **extra}


def test_three_light_cards_become_one_card_with_three_sections():
    assert _plan(_topic(15, 15, 15)) == [["t1-g1", "t1-g2", "t1-g3"]]


def test_at_most_three_sections_per_card():
    assert _plan(_topic(5, 5, 5, 5, 5)) == [["t1-g1", "t1-g2", "t1-g3"], ["t1-g4", "t1-g5"]]


def test_light_cards_in_different_topics_stay_separate():
    topics, _ = pack_topics([_topic(15, topic_id="a"), _topic(15, topic_id="b")])
    assert [merge_plan(t)["cards"] for t in topics] == [[], []]


def test_a_card_at_or_above_the_limit_is_never_merged_and_is_not_jumped_over():
    assert _plan(_topic(10, 33, 10)) == []
    assert _plan(_topic(10, 32, 10)) == []
    assert _plan(_topic(10, 31, 10)) == [["t1-g1", "t1-g2", "t1-g3"]]


def test_merged_cards_never_exceed_a_full_card_even_with_their_titles():
    # 31 + 31 fits only because two titles (8 each) bring it to 78; a third never fits
    assert _plan(_topic(31, 31, 31)) == [["t1-g1", "t1-g2"]]
    for step in (1, 3, 7, 11, 13):
        topic = _topic(*[(i * step) % 45 + 1 for i in range(40)])
        cards = {c["group_id"]: c for c in pack_topics([topic])[0][0]["cards"]}
        plan = _plan(topic)
        assert plan
        order = list(cards)
        for run in plan:
            assert 2 <= len(run) <= 3
            assert sum(titled_weight(cards[g]) for g in run) <= TARGET_MAX_WEIGHT
            assert all(section_weight(cards[g]) < 32 for g in run)
            start = order.index(run[0])
            assert order[start:start + len(run)] == run  # neighbours, in order


def test_parts_of_a_split_card_and_tables_are_never_merged():
    split = _topic(10, 10, 10)
    split["cards"][1]["content"] = [{"type": "paragraph", "text": _words(30, f"s{i}")} for i in range(3)]
    parts = [c for c in pack_topics([split])[0][0]["cards"] if c["group_id"] == "t1-g2"]
    assert len(parts) == 2 and section_weight(parts[1]) < 32  # the last part is light, still not merged
    assert _plan(split) == []

    table = _topic(10, 10, 10)
    table["cards"][1]["content"] = [{"type": "table", "rows": [["a", "b"], ["c", "d"]]}]
    assert _plan(table) == []
    # also when simplified mode shows the AI's text instead of the table
    assert _plan(table, {f"t1-g{i}": _ai("Short.") for i in (1, 2, 3)}, "simplified_cards") == []


def test_simplified_cards_are_merged_by_their_own_size():
    topic = _topic(50, 50)
    light = {"t1-g1": _ai(_words(10, "a")), "t1-g2": _ai(_words(10, "b"))}
    assert _plan(topic, light) == []
    assert _plan(topic, light, "simplified_cards") == [["t1-g1", "t1-g2"]]


def test_plan_is_sent_to_the_player_but_not_stored(client):  # noqa: F811
    text = "# T\n\n## One\n\n" + _words(26, "a") + "\n\n## Two\n\n" + _words(26, "b")
    chunked = client.post("/api/documents/chunk", json={"text": text}).get_json()
    ids = [c["group_id"] for c in chunked["topics"][0]["cards"]]
    assert chunked["topics"][0]["card_merges"]["cards"] == [ids]
    assert [c["title"] for c in chunked["topics"][0]["cards"]] == ["One", "Two"]

    token = _register(client, "merge-plan@example.com")
    body = client.post("/api/documents", headers=_auth(token), json={
        "title": "T", "content_hash": "merge-plan", "topics": chunked["topics"]}).get_json()["document"]
    assert body["topics"][0]["card_merges"]["cards"] == [ids]

    conn = sqlite3.connect(flask_app_module.DB_PATH)
    conn.row_factory = sqlite3.Row
    stored = docstore.load_raw_topics(conn, body["id"])
    conn.close()
    assert stored == chunk_pasted_text(text)["topics"]
