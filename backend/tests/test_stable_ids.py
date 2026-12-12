"""Content-based card ids (chunking/ids.py), and moving a saved document onto
re-chunked cards without misattaching anything (rechunk.py)."""

import json
import logging
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import documents_store as docstore  # noqa: E402
import learner_topics  # noqa: E402
import quiz_bank  # noqa: E402
import rechunk  # noqa: E402
from chunking import chunk_extracted  # noqa: E402
from chunking.ids import has_stable_ids  # noqa: E402
from tests.test_documents_persistence import _auth, _register, client, flask_app_module  # noqa: E402,F401
from tests.test_packing import _old_enhancement, _old_software_evolution_topic  # noqa: E402

USER = 1


def _words(n, prefix):
    return " ".join(f"{prefix}{i}" for i in range(n)) + "."


DECK = [
    ("Arrays", _words(20, "arr")),
    ("Linked lists", _words(150, "link")),  # long enough for several parts
    ("Stacks", _words(20, "stack")),
    ("Queues", _words(20, "queue")),
]


def _chunk(slides, section="Data structures"):
    """slides: (title, text) pairs, after a title slide and one section slide."""
    blocks = [{"type": "slide_title", "text": "Course", "location": {"slide": 1}},
              {"type": "slide_title", "text": section, "location": {"slide": 2}}]
    for number, (title, text) in enumerate(slides, start=3):
        where = {"slide": number}
        if title:
            blocks.append({"type": "slide_title", "text": title, "location": where})
        # two sentences per block at most, so long texts can be split
        for i in range(0, len(text.split()), 30):
            blocks.append({"type": "list_item", "level": 0, "text": " ".join(text.split()[i:i + 30]), "location": where})
    return chunk_extracted(
        {"title": "Course", "source_type": "pptx", "layout": "slides", "warnings": [], "blocks": blocks}
    )["topics"]


def _ids(topics):
    return {card["title"]: card["group_id"] for topic in topics for card in topic["cards"]}


# ---------------------------------------------------------------------------
# Ids
# ---------------------------------------------------------------------------


def test_rechunking_the_same_document_gives_the_same_ids():
    first, second = _chunk(DECK), _chunk(DECK)
    assert first == second
    assert has_stable_ids(first)


def test_inserting_a_slide_does_not_change_other_ids():
    before = _chunk(DECK)
    after = _chunk(DECK[:1] + [("Hash tables", _words(150, "hash"))] + DECK[1:])
    assert _ids(before).items() <= _ids(after).items()
    assert before[0]["id"] == after[0]["id"]
    assert len(set(_ids(after).values())) == 5


def test_parts_keep_the_parent_id_plus_a_part_number():
    parts = [c for c in _chunk(DECK)[0]["cards"] if c["title"] == "Linked lists"]
    assert len(parts) > 1
    assert len({c["group_id"] for c in parts}) == 1
    assert [c["id"] for c in parts] == [f"{c['group_id']}-p{c['part_number']}" for c in parts]


def test_identical_and_one_line_cards_still_get_unique_ids():
    topics = _chunk([("Quiz", _words(10, "same")), ("Break", _words(9, "x")), ("Quiz", _words(10, "same")),
                     (None, "Hello world"), (None, "Good morning")])
    ids = [c["group_id"] for c in topics[0]["cards"]]
    assert len(set(ids)) == len(ids) == 5
    # untitled one-line slides are told apart by their text, not by their order
    swapped = _chunk([(None, "Good morning"), (None, "Hello world")])
    assert {c["title"]: c["group_id"] for c in topics[0]["cards"] if c["title"] == "Hello world"}.items() <= _ids(swapped).items()


# ---------------------------------------------------------------------------
# Moving a saved document onto new cards
# ---------------------------------------------------------------------------


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE topics (id INTEGER PRIMARY KEY, name TEXT)")
    docstore.init_documents_tables(connection)
    learner_topics.init_learner_topic_tables(connection, docstore._ensure_column)
    for table in ("questions (id INTEGER PRIMARY KEY, text TEXT, topic_id INTEGER)",
                  "options (id INTEGER PRIMARY KEY, question_id INTEGER, text TEXT, is_correct BOOLEAN, explanation TEXT)",
                  "attempts (id INTEGER PRIMARY KEY, user_id INTEGER, question_id INTEGER)",
                  "user_stats (id INTEGER PRIMARY KEY, question_id INTEGER)"):
        connection.execute(f"CREATE TABLE {table}")
    quiz_bank.init_quiz_bank(connection, docstore._ensure_column)
    yield connection
    connection.close()


def _with_position_ids(topics):
    """The same cards as saved before this change: topic-1, card-group-1, card-1..."""
    result, counter, groups = [], 0, {}
    for number, topic in enumerate(topics, start=1):
        cards = []
        for card in topic["cards"]:
            counter += 1
            group_id = groups.setdefault(card["group_id"], f"card-group-{counter}")
            cards.append({**card, "id": f"card-{counter}", "group_id": group_id, "topic_id": f"topic-{number}"})
        result.append({**topic, "id": f"topic-{number}", "cards": cards})
    return result


def _ai(text):
    return {"title": "T", "explanation": text, "key_terms": [], "example": None, "parts": [], "total_parts": 1}


def _question(text, group_id):
    return {"question": text, "options": ["a", "b"], "correct_index": 0, "explanation": "e", "group_id": group_id}


def _save_with_progress(conn, topics):
    """Saves `topics` and marks, simplifies and quizzes every card, resuming at Queues."""
    document_id = docstore.create_document(conn, USER, "Course", "pptx", "slides", "hash", topics, [])
    ids = _ids(topics)
    topic_id = topics[0]["id"]
    for title, status in (("Arrays", "got_it"), ("Linked lists", "confused"), ("Stacks", None), ("Queues", "got_it")):
        docstore.update_progress(conn, USER, document_id, ids[title], status, title == "Stacks", True, True)
        docstore.save_explain_simpler(conn, document_id, ids[title], 1, {"simple_explanation": f"simpler {title}"})
    docstore.save_enhancement_state(
        conn, document_id, {gid: _ai(f"AI {title}") for title, gid in ids.items()},
        {topic_id: [_question(f"About {title}?", gid) for title, gid in ids.items()]},
    )
    for index in range(4):
        docstore.save_quiz_answer(conn, USER, document_id, topic_id, index, index % 2)
    docstore.update_position(conn, USER, document_id, 5, {"kind": "card", "group_id": ids["Queues"], "part_number": 1})
    return document_id


def _state(conn, document_id):
    """Everything attached to each card, by card title."""
    detail = docstore.get_document_detail(conn, USER, document_id)
    titles = {c["group_id"]: c["title"] for t in detail["topics"] for c in t["cards"]}
    enhancement, _ = docstore.load_enhancement_state(conn, document_id)
    state = {
        title: {
            "status": next(c["status"] for t in detail["topics"] for c in t["cards"] if c["group_id"] == gid),
            "saved": next(c["saved"] for t in detail["topics"] for c in t["cards"] if c["group_id"] == gid),
            "ai": (enhancement.get(gid) or {}).get("explanation"),
            "simpler": (docstore.get_cached_explain_simpler(conn, document_id, gid, 1) or {}).get("simple_explanation"),
        }
        for gid, title in titles.items()
    }
    for topic in detail["topics"]:
        for q in topic["quick_check"] or []:
            answer = detail["quiz_results"].get(topic["id"], {}).get(str(q["index"]))
            state[titles[q["group_id"]]]["quiz"] = (q["question"], answer and answer["correct"])
    position = detail["last_position"]
    return state, position and titles[position["group_id"]]


@pytest.mark.parametrize("save_as", [lambda t: t, _with_position_ids], ids=["stable ids", "old position ids"])
def test_progress_survives_a_rechunk_with_an_inserted_slide(conn, save_as):
    document_id = _save_with_progress(conn, save_as(_chunk(DECK)))
    before, resume = _state(conn, document_id)
    assert before["Arrays"] == {"status": "got_it", "saved": False, "ai": "AI Arrays", "simpler": "simpler Arrays",
                                "quiz": ("About Arrays?", True)}
    assert resume == "Queues"

    new_topics = _chunk([("Hash tables", _words(150, "hash"))] + DECK)
    stats = rechunk.replace_cards(conn, document_id, new_topics)

    after, resume = _state(conn, document_id)
    assert {title: after[title] for title in before} == before
    assert after["Hash tables"] == {"status": None, "saved": False, "ai": None, "simpler": None}
    assert resume == "Queues"
    assert stats == {"matched": 4, "dropped": {kind: 0 for kind in rechunk.DROPPED_KINDS}}


def test_changed_cards_lose_their_marks_instead_of_passing_them_on(conn, caplog):
    document_id = _save_with_progress(conn, _with_position_ids(_chunk(DECK)))
    new_topics = _chunk([DECK[0], ("Trees", _words(20, "tree")), DECK[2], ("Queues", _words(20, "rewritten"))])

    with caplog.at_level(logging.INFO, logger="rechunk"):
        stats = rechunk.replace_cards(conn, document_id, new_topics)

    state, resume = _state(conn, document_id)
    assert state["Arrays"]["ai"] == "AI Arrays" and state["Stacks"]["saved"] is True
    empty = {"status": None, "saved": False, "ai": None, "simpler": None}
    assert state["Trees"] == empty and state["Queues"] == empty
    assert resume is None  # the resumed card is gone: start over rather than open another one
    assert state["Stacks"]["quiz"] == ("About Stacks?", True)  # renumbered from 2 to 1, answer moved along
    assert stats["dropped"] == {"cards": 2, "marks": 2, "ai_texts": 2, "cached_explanations": 2,
                                "quick_checks": 2, "answers": 2, "positions": 1}
    assert "Dropped: 2 cards, 2 marks" in caplog.text
    # the answer history still counts towards understanding
    assert conn.execute("SELECT COUNT(*) FROM quick_check_attempts").fetchone()[0] == 4


def test_migration_merges_old_cont_cards_and_everything_on_them(conn):
    topic = _old_software_evolution_topic()
    document_id = docstore.create_document(conn, USER, "SE", "pptx", "slides", "h", [topic], [])
    docstore.save_enhancement_state(conn, document_id, _old_enhancement(),
                                    {"topic-1": [_question("Q?", "card-group-9")]})
    docstore.update_progress(conn, USER, document_id, "card-group-9", "confused", True, True, True)
    docstore.update_position(conn, USER, document_id, 3, {"kind": "card", "group_id": "card-group-9", "part_number": 2})
    shown_before = docstore.get_document_detail(conn, USER, document_id)["topics"][0]

    stats = rechunk.migrate_document_ids(conn, document_id)
    assert stats["matched"] == 1 and not any(stats["dropped"].values())

    detail = docstore.get_document_detail(conn, USER, document_id)
    shown = detail["topics"][0]
    texts = lambda cards: [[b["text"] for b in (c["enhanced"] or c)["content"]] for c in cards]  # noqa: E731
    assert texts(shown["cards"]) == texts(shown_before["cards"])
    assert texts(shown["simplified_cards"]) == texts(shown_before["simplified_cards"])
    card = shown["cards"][0]
    assert (card["title"], card["status"], card["saved"]) == ("SOFTWARE EVOLUTION", "confused", True)
    assert shown["quick_check"][0]["group_id"] == detail["last_position"]["group_id"] == card["group_id"]

    assert rechunk.migrate_document_ids(conn, document_id) is None  # running again does nothing


def test_migrated_ids_equal_those_of_a_fresh_upload(conn):
    fresh = _chunk(DECK)
    document_id = docstore.create_document(conn, USER, "Course", "pptx", "slides", "h", _with_position_ids(fresh), [])
    rechunk.migrate_document_ids(conn, document_id)
    assert docstore.load_raw_topics(conn, document_id) == fresh


def test_repeated_title_that_is_its_own_card_keeps_its_own_mark(conn):
    # Same title, not on consecutive slides: two cards when chunked, one when displayed.
    topics = _chunk([("Loops", _words(40, "a")), ("Agenda", "x"), ("Loops", _words(40, "b"))])
    old = _with_position_ids(topics)
    document_id = docstore.create_document(conn, USER, "Course", "pptx", "slides", "h", old, [])
    docstore.save_enhancement_state(conn, document_id, {old[0]["cards"][1]["group_id"]: _ai("second")}, {})
    rechunk.replace_cards(conn, document_id, topics)
    enhancement, _ = docstore.load_enhancement_state(conn, document_id)
    assert enhancement == {topics[0]["cards"][1]["group_id"]: _ai("second")}


def test_failed_rechunk_changes_nothing(conn, monkeypatch):
    document_id = _save_with_progress(conn, _chunk(DECK))
    before = _state(conn, document_id)
    monkeypatch.setattr(rechunk, "_move_positions", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        rechunk.replace_cards(conn, document_id, _chunk(DECK[1:]))
    assert _state(conn, document_id) == before


def test_uploading_a_saved_file_again_updates_its_cards_and_keeps_marks(client):  # noqa: F811
    token = _register(client, "rechunk@example.com")
    fresh = _chunk(DECK)

    def upload(topics):
        return client.post("/api/documents", headers=_auth(token), json={
            "title": "Course", "source_type": "pptx", "layout": "slides", "content_hash": "again",
            "topics": topics, "warnings": []}).get_json()

    document_id = upload(_with_position_ids(fresh))["document"]["id"]
    client.patch(f"/api/documents/{document_id}/progress", headers=_auth(token),
                 json={"group_id": "card-group-1", "status": "got_it"})

    body = upload(fresh)
    assert body["duplicate"] is True and body["document"]["id"] == document_id
    marks = {c["group_id"]: c["status"] for c in body["document"]["topics"][0]["cards"]}
    assert marks[_ids(fresh)["Arrays"]] == "got_it"
    assert sum(status is not None for status in marks.values()) == 1

    conn = sqlite3.connect(flask_app_module.DB_PATH)
    stored = json.loads(conn.execute("SELECT topics_json FROM document_cards WHERE document_id = ?",
                                     (document_id,)).fetchone()[0])
    conn.close()
    assert stored == fresh


def test_ai_job_only_fills_in_missing_cards_and_keeps_the_quick_check(client):  # noqa: F811
    from llm import jobs

    token = _register(client, "missing-ai@example.com")
    topics = _chunk(DECK)
    ids = _ids(topics)
    document_id = client.post("/api/documents", headers=_auth(token), json={
        "title": "Course", "source_type": "pptx", "layout": "slides", "content_hash": "gap",
        "topics": topics}).get_json()["document"]["id"]
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    conn.row_factory = sqlite3.Row
    quiz = {topics[0]["id"]: [_question("About Arrays?", ids["Arrays"])]}
    docstore.save_enhancement_state(
        conn, document_id, {gid: _ai(title) for title, gid in ids.items() if title != "Stacks"}, quiz)
    docstore.save_question_state(conn, document_id, {"target": 4, "done": True})

    class Provider:
        prompts = []

        def complete_json(self, _system, prompt):
            self.prompts.append(prompt)
            return json.dumps({"cards": [{"card_index": 0, "title": "Stacks", "explanation": "stack1 stack2 stack3.",
                                          "key_terms": [], "example": None}], "quick_check": []})

    jobs._run_job(document_id, flask_app_module.DB_PATH, Provider())
    enhancement, quick_checks = docstore.load_enhancement_state(conn, document_id)
    conn.close()
    assert len(Provider.prompts) == 1 and "Title: Stacks" in Provider.prompts[0] and "Arrays" not in Provider.prompts[0]
    assert enhancement[ids["Stacks"]]["explanation"] == "stack1 stack2 stack3."
    assert enhancement[ids["Arrays"]] == _ai("Arrays")
    assert quick_checks == quiz
