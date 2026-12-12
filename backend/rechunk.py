"""Replaces a saved document's cards without losing or misattaching what the learner
built on them.

Used in two places:
- re-uploading a file that is already saved (new chunking rules reach the old copy),
- the one-off migration from position ids ("card-group-9") to content ids
  (scripts/migrate_card_ids.py).

Every old card is matched to a new one by content (chunking/ids.py), never by
position. Marks, AI text, cached explanations, quick checks and the resume position
move with a matched card. Whatever belongs to a card with no match is dropped, and
counted in the returned stats and the log.
"""

import json
import logging
import sqlite3
from collections import Counter

import quiz_bank
from chunking.ids import IdAllocator, has_stable_ids
from chunking.packing import merged_explanation, pack_topics

logger = logging.getLogger(__name__)

DROPPED_KINDS = ("cards", "marks", "ai_texts", "cached_explanations", "quick_checks", "answers", "positions")

# Answers whose question is gone stay in the history under this topic id: the learner
# did give them, and they feed topic understanding (which never reads the topic id).
REMOVED_TOPIC_ID = "removed"
_FINAL_CHECK_ID = "__final__"  # same constant as useReelStore.ts


def migrate_document_ids(conn: sqlite3.Connection, document_id: int):
    """Gives a document saved with position ids content ids, in place. "CONT..." cards
    are merged first, so the ids equal those a fresh upload of the same file gets.
    Returns stats, or None when there is nothing to do."""
    topics = _load_topics(conn, document_id)
    if not topics or has_stable_ids(topics):
        return None
    return replace_cards(conn, document_id, _with_stable_ids(topics))


def replace_cards(conn: sqlite3.Connection, document_id: int, new_topics: list, warnings: list = None):
    """Stores `new_topics` (with content ids) and moves everything keyed by the old
    cards onto them. All or nothing: any error leaves the document as it was."""
    try:
        stats = _replace_cards(conn, document_id, new_topics, warnings)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    logger.info(
        "Re-chunked document %s: %d card(s) matched. Dropped: %s",
        document_id, stats["matched"], ", ".join(f"{stats['dropped'][kind]} {kind}" for kind in DROPPED_KINDS),
    )
    return stats


def _load_topics(conn, document_id):
    row = conn.execute("SELECT topics_json FROM document_cards WHERE document_id = ?", (document_id,)).fetchone()
    return json.loads(row[0]) if row else None


def _with_stable_ids(topics: list) -> list:
    """The same cards as `topics`, with continuation cards merged and content ids."""
    packed, _ = pack_topics(topics)
    ids = IdAllocator()
    result = []
    for topic in packed:
        topic_id = ids.topic_id(topic["title"])
        cards = []
        for group in _groups([topic]):
            group_id = ids.card_id(group["title"], group["title_source"], group["content"])
            for card in group["cards"]:
                stored = {k: v for k, v in card.items() if k != "enhanced"}
                cards.append({**stored, "id": f"{group_id}-p{card['part_number']}",
                              "group_id": group_id, "topic_id": topic_id})
        result.append({"id": topic_id, "title": topic["title"], "order": topic["order"], "cards": cards})
    return result


def _groups(topics: list) -> list:
    """One entry per logical card, in document order, with its parts' text joined."""
    groups: dict = {}
    for topic in topics:
        for card in topic.get("cards", []):
            group = groups.setdefault(card["group_id"], {
                "group_id": card["group_id"], "title": card["title"],
                "title_source": card.get("title_source"), "topic_id": topic["id"], "content": [], "cards": [],
            })
            group["content"].extend(card.get("content", []))
            group["cards"].append(card)
    return list(groups.values())


def _match_cards(old_topics: list, new_topics: list):
    """Returns (card_map, members): card_map sends each old group id to its new one,
    members lists which old groups each new card is made of."""
    new_ids = {group["group_id"] for group in _groups(new_topics)}
    packed, alias = pack_topics(old_topics)
    ids, own_ids = IdAllocator(), IdAllocator()
    card_map, members = {}, {}

    # A card that display merges into the previous one ("CONT...", repeated title) but
    # that is a card of its own in the new chunking belongs to that card.
    for group in _groups(old_topics):
        own_id = own_ids.card_id(group["title"], group["title_source"], group["content"])
        if group["group_id"] in alias and own_id in new_ids:
            members[own_id] = [group["group_id"]]
            card_map[group["group_id"]] = own_id

    for group in _groups(packed):
        merged_in = [gid for gid, target in alias.items() if target == group["group_id"] and gid not in card_map]
        old_ids = [group["group_id"]] + merged_in
        new_id = ids.card_id(group["title"], group["title_source"], group["content"])
        if new_id in new_ids:
            members[new_id] = old_ids
            card_map.update({old_id: new_id for old_id in old_ids})
    return card_map, members


def _match_topics(old_topics: list, new_topics: list) -> dict:
    new_ids = {topic["id"] for topic in new_topics}
    ids = IdAllocator()
    matches = {topic["id"]: ids.topic_id(topic["title"]) for topic in old_topics}
    return {old: new for old, new in matches.items() if new in new_ids}


def _replace_cards(conn, document_id, new_topics, warnings) -> dict:
    row = conn.execute(
        "SELECT topics_json, warnings_json, enhancement_json, quick_checks_json, explain_simpler_json"
        " FROM document_cards WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    old_topics, old_warnings, enhancement, quick_checks, explanations = (json.loads(value) for value in row)

    card_map, members = _match_cards(old_topics, new_topics)
    topic_map = _match_topics(old_topics, new_topics)
    old_ids = {group["group_id"] for group in _groups(old_topics)}
    dropped = Counter({kind: 0 for kind in DROPPED_KINDS})
    dropped["cards"] = len(old_ids - set(card_map))

    new_enhancement = _move_enhancement(enhancement, members, new_topics, dropped)
    new_explanations = _move_explanations(explanations, members, dropped)
    new_checks, question_map = _move_quick_checks(quick_checks, card_map, topic_map, new_topics, dropped)

    conn.execute(
        """UPDATE document_cards SET topics_json = ?, warnings_json = ?, enhancement_json = ?,
           quick_checks_json = ?, explain_simpler_json = ?, question_state_json = '{}' WHERE document_id = ?""",
        (json.dumps(new_topics), json.dumps(old_warnings if warnings is None else warnings),
         json.dumps(new_enhancement), json.dumps(new_checks), json.dumps(new_explanations), document_id),
    )
    conn.execute(
        "UPDATE documents SET card_count = ? WHERE id = ?", (len(_groups(new_topics)), document_id)
    )
    quiz_bank.sync_document(conn, document_id)
    _move_marks(conn, document_id, card_map, members, dropped)
    _move_answers(conn, document_id, question_map, dropped)
    _move_positions(conn, document_id, card_map, topic_map, members, dropped)

    return {"matched": len(members), "dropped": dict(dropped)}


def _move_enhancement(enhancement, members, new_topics, dropped) -> dict:
    moved = {}
    kept_old = set()
    titles = {group["group_id"]: group["title"] for group in _groups(new_topics)}
    for new_id, old_ids in members.items():
        merged = merged_explanation([enhancement.get(old_id) for old_id in old_ids], titles[new_id])
        if merged:
            moved[new_id] = merged
            kept_old.update(old_ids)
    dropped["ai_texts"] += len(set(enhancement) - kept_old)
    return moved


def _move_explanations(explanations, members, dropped) -> dict:
    # An explanation written for one half of a merged card would be wrong for the
    # whole card, so only cards that were a single card before keep theirs.
    single = {old_ids[0]: new_id for new_id, old_ids in members.items() if len(old_ids) == 1}
    moved = {}
    for key, value in explanations.items():
        old_id, _, level = key.rpartition(":")
        if old_id in single:
            moved[f"{single[old_id]}:{level}"] = value
        else:
            dropped["cached_explanations"] += 1
    return moved


def _move_quick_checks(quick_checks, card_map, topic_map, new_topics, dropped):
    """A question follows the card it asks about, into whichever topic holds it now.
    Returns the new checks and {(old topic, old index): (new topic, new index)}."""
    topic_of_card = {g["group_id"]: g["topic_id"] for g in _groups(new_topics)}
    moved, question_map = {}, {}
    for old_topic, questions in quick_checks.items():
        if old_topic in topic_map:
            # An empty list means "already generated", so it is worth keeping.
            moved.setdefault(topic_map[old_topic], [])
        for index, question in enumerate(questions):
            group_id = question.get("group_id")
            new_group = card_map.get(group_id) if group_id else None
            new_topic = topic_of_card.get(new_group) if group_id else topic_map.get(old_topic)
            if new_topic is None:
                dropped["quick_checks"] += 1
                continue
            target = moved.setdefault(new_topic, [])
            question_map[(old_topic, index)] = (new_topic, len(target))
            target.append({**question, "group_id": new_group})
    return moved, question_map


def _move_marks(conn, document_id, card_map, members, dropped) -> None:
    rows = conn.execute(
        "SELECT user_id, group_id, status, saved, updated_at FROM card_progress WHERE document_id = ?", (document_id,)
    ).fetchall()
    conn.execute("DELETE FROM card_progress WHERE document_id = ?", (document_id,))
    rank = {old_id: position for old_ids in members.values() for position, old_id in enumerate(old_ids)}
    marks: dict = {}
    # The card's own mark wins over one from a card merged into it.
    for user_id, group_id, status, saved, updated_at in sorted(rows, key=lambda r: rank.get(r[1], 0)):
        if group_id not in card_map:
            dropped["marks"] += 1
            continue
        mark = marks.setdefault((user_id, card_map[group_id]), [None, 0, updated_at])
        mark[0] = mark[0] or status
        mark[1] = int(bool(mark[1] or saved))
        mark[2] = max(mark[2], updated_at)
    conn.executemany(
        "INSERT INTO card_progress (user_id, document_id, group_id, status, saved, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        [(user_id, document_id, group_id, *mark) for (user_id, group_id), mark in marks.items()],
    )


def _move_answers(conn, document_id, question_map, dropped) -> None:
    rows = conn.execute(
        "SELECT user_id, topic_id, question_index, selected_index, is_correct, updated_at"
        " FROM quiz_answers WHERE document_id = ?", (document_id,)
    ).fetchall()
    conn.execute("DELETE FROM quiz_answers WHERE document_id = ?", (document_id,))
    for user_id, topic_id, index, selected, correct, updated_at in rows:
        target = question_map.get((topic_id, index))
        if target is None:
            dropped["answers"] += 1
            continue
        conn.execute(
            "INSERT INTO quiz_answers (user_id, document_id, topic_id, question_index, selected_index, is_correct, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, document_id, *target, selected, correct, updated_at),
        )

    for table in ("quick_check_attempts", "quick_check_flags"):
        for row_id, topic_id, index in conn.execute(
            f"SELECT id, topic_id, question_index FROM {table} WHERE document_id = ?", (document_id,)
        ).fetchall():
            new_topic, new_index = question_map.get((topic_id, index), (REMOVED_TOPIC_ID, index))
            conn.execute(
                f"UPDATE {table} SET topic_id = ?, question_index = ? WHERE id = ?", (new_topic, new_index, row_id)
            )


def _move_positions(conn, document_id, card_map, topic_map, members, dropped) -> None:
    for user_id, index, anchor_json in conn.execute(
        "SELECT user_id, last_card_index, last_anchor_json FROM document_position WHERE document_id = ?", (document_id,)
    ).fetchall():
        anchor = json.loads(anchor_json) if anchor_json else None
        moved = _move_anchor(anchor, card_map, topic_map, members)
        if moved is None:
            # A bare index would open some unrelated card: start from the beginning.
            if anchor or index:
                dropped["positions"] += 1
            index = 0
        conn.execute(
            "UPDATE document_position SET last_card_index = ?, last_anchor_json = ? WHERE user_id = ? AND document_id = ?",
            (index, json.dumps(moved) if moved else None, user_id, document_id),
        )


def _move_anchor(anchor, card_map, topic_map, members):
    if not anchor:
        return None
    if anchor.get("kind") == "card":
        new_id = card_map.get(anchor.get("group_id"))
        if new_id is None:
            return None
        was_first = members[new_id][0] == anchor["group_id"]
        return {**anchor, "group_id": new_id, "part_number": anchor["part_number"] if was_first else 1}
    if anchor.get("topic_id") == _FINAL_CHECK_ID:
        return anchor
    new_topic = topic_map.get(anchor.get("topic_id"))
    return {**anchor, "topic_id": new_topic} if new_topic else None
