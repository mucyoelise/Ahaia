import os
import sqlite3
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ["DB_PATH"] = _tmp_db_path

import app as flask_app_module  # noqa: E402

flask_app_module.app.config["TESTING"] = True


SAMPLE_TOPICS = [
    {
        "id": "topic-1",
        "title": "Cell Biology",
        "order": 1,
        "cards": [
            {
                "id": "card-1",
                "topic_id": "topic-1",
                "title": "Organelles",
                "order": 1,
                "content": [{"type": "paragraph", "text": "Cells have organelles."}],
                "source": {"page": 1},
                "word_count": 3,
                "estimated_read_seconds": 5,
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "group_id": "card-group-1",
            },
            {
                "id": "card-2",
                "topic_id": "topic-1",
                "title": "Membranes",
                "order": 2,
                "content": [{"type": "paragraph", "text": "Membranes control the cell."}],
                "source": {"page": 2},
                "word_count": 4,
                "estimated_read_seconds": 5,
                "title_source": "heading",
                "part_number": 1,
                "total_parts": 1,
                "group_id": "card-group-2",
            },
        ],
    }
]


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _register(client, email):
    response = client.post("/auth/register", json={"email": email, "password": "testpass123"})
    assert response.status_code == 201, response.get_json()
    return response.get_json()["token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _save_document(client, token, content_hash="hash-abc", title="Cell Biology"):
    return client.post(
        "/api/documents",
        json={
            "title": title,
            "source_type": "pdf",
            "layout": "document",
            "content_hash": content_hash,
            "topics": SAMPLE_TOPICS,
            "warnings": [],
        },
        headers=_auth(token),
    )


# ---------------------------------------------------------------------------
# Schema: additive only, never breaks existing tables/data
# ---------------------------------------------------------------------------


def test_init_db_is_additive_and_preserves_existing_data():
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    conn.execute("INSERT INTO topics (name) VALUES ('Pre-existing Topic')")
    conn.commit()
    conn.close()

    flask_app_module.init_db()  # simulate an app restart / redeploy

    conn = sqlite3.connect(flask_app_module.DB_PATH)
    row = conn.execute("SELECT name FROM topics WHERE name = 'Pre-existing Topic'").fetchone()
    assert row is not None

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert {"documents", "document_cards", "card_progress", "document_position"} <= tables


# ---------------------------------------------------------------------------
# Save / load a document
# ---------------------------------------------------------------------------


def test_save_and_load_document_round_trips_topics_and_cards(client):
    token = _register(client, "student1@example.com")

    save_response = _save_document(client, token)
    assert save_response.status_code == 201
    body = save_response.get_json()
    assert body["duplicate"] is False
    document_id = body["document"]["id"]
    assert body["document"]["card_count"] == 2

    get_response = client.get(f"/api/documents/{document_id}", headers=_auth(token))
    assert get_response.status_code == 200
    detail = get_response.get_json()
    assert detail["title"] == "Cell Biology"
    assert detail["topics"][0]["cards"][0]["title"] == "Organelles"
    assert detail["topics"][0]["cards"][0]["status"] is None  # no progress yet
    assert detail["last_card_index"] == 0


def test_saving_requires_login(client):
    response = client.post(
        "/api/documents",
        json={"title": "x", "source_type": "pdf", "layout": "document", "content_hash": "h", "topics": []},
    )
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Duplicate upload detection (per user, by content_hash)
# ---------------------------------------------------------------------------


def test_same_user_reuploading_same_content_hash_is_flagged_as_duplicate(client):
    token = _register(client, "student2@example.com")

    first = _save_document(client, token, content_hash="same-hash")
    first_id = first.get_json()["document"]["id"]

    second = _save_document(client, token, content_hash="same-hash")
    assert second.status_code == 200
    second_body = second.get_json()
    assert second_body["duplicate"] is True
    assert second_body["document"]["id"] == first_id

    conn = sqlite3.connect(flask_app_module.DB_PATH)
    count = conn.execute(
        "SELECT COUNT(*) FROM documents WHERE content_hash = 'same-hash'"
    ).fetchone()[0]
    conn.close()
    assert count == 1  # no duplicate row was created


def test_different_users_can_each_save_the_same_content_hash(client):
    token_a = _register(client, "student3a@example.com")
    token_b = _register(client, "student3b@example.com")

    response_a = _save_document(client, token_a, content_hash="shared-hash")
    response_b = _save_document(client, token_b, content_hash="shared-hash")

    assert response_a.get_json()["duplicate"] is False
    assert response_b.get_json()["duplicate"] is False  # different user, not a duplicate for them


def test_reset_clears_progress_and_position_for_a_duplicate_start_fresh(client):
    token = _register(client, "student4@example.com")
    document_id = _save_document(client, token, content_hash="reset-hash").get_json()["document"]["id"]

    client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "got_it"},
        headers=_auth(token),
    )
    client.patch(f"/api/documents/{document_id}/position", json={"last_card_index": 1}, headers=_auth(token))

    reset_response = client.post(f"/api/documents/{document_id}/reset", headers=_auth(token))
    assert reset_response.status_code == 200

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert detail["last_card_index"] == 0
    assert all(card["status"] is None for topic in detail["topics"] for card in topic["cards"])


def test_start_fresh_with_new_cards_replaces_the_stored_cards(client):
    token = _register(client, "student4b@example.com")
    document_id = _save_document(client, token, content_hash="rechunk-hash").get_json()["document"]["id"]

    new_topics = [{
        "id": "topic-1", "title": "Rechunked", "order": 1,
        "cards": [{
            "id": "card-1", "topic_id": "topic-1", "title": "Software Paradigms", "order": 1,
            "content": [{"type": "paragraph", "text": "Merged content."}], "source": {},
            "word_count": 2, "estimated_read_seconds": 5, "title_source": "slide_title",
            "part_number": 1, "total_parts": 1, "group_id": "card-group-1",
        }],
    }]
    response = client.post(
        f"/api/documents/{document_id}/reset", json={"topics": new_topics}, headers=_auth(token)
    )
    assert response.status_code == 200

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert [t["title"] for t in detail["topics"]] == ["Rechunked"]
    assert detail["topics"][0]["cards"][0]["title"] == "Software Paradigms"
    assert detail["card_count"] == 1


def test_reset_rejects_invalid_topics(client):
    token = _register(client, "student4c@example.com")
    document_id = _save_document(client, token, content_hash="bad-topics").get_json()["document"]["id"]
    response = client.post(f"/api/documents/{document_id}/reset", json={"topics": "nope"}, headers=_auth(token))
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Progress per group_id (shared across continuation parts)
# ---------------------------------------------------------------------------


def test_card_progress_status_update(client):
    token = _register(client, "student5@example.com")
    document_id = _save_document(client, token, content_hash="progress-hash").get_json()["document"]["id"]

    response = client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "confused"},
        headers=_auth(token),
    )
    assert response.status_code == 200
    assert response.get_json() == {"group_id": "card-group-1", "status": "confused", "saved": False}

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    card = detail["topics"][0]["cards"][0]
    assert card["status"] == "confused"
    assert card["saved"] is False


def test_card_progress_partial_update_preserves_other_field(client):
    token = _register(client, "student6@example.com")
    document_id = _save_document(client, token, content_hash="progress-hash-2").get_json()["document"]["id"]

    client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "got_it"},
        headers=_auth(token),
    )
    # Only toggling "saved" now — status must stay "got_it", not reset to null.
    response = client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "saved": True},
        headers=_auth(token),
    )
    assert response.get_json() == {"group_id": "card-group-1", "status": "got_it", "saved": True}


def test_invalid_progress_status_is_rejected(client):
    token = _register(client, "student7@example.com")
    document_id = _save_document(client, token, content_hash="progress-hash-3").get_json()["document"]["id"]

    response = client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "nonsense"},
        headers=_auth(token),
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Position save / resume
# ---------------------------------------------------------------------------


def test_position_save_and_resume(client):
    token = _register(client, "student8@example.com")
    document_id = _save_document(client, token, content_hash="position-hash").get_json()["document"]["id"]

    response = client.patch(
        f"/api/documents/{document_id}/position", json={"last_card_index": 3}, headers=_auth(token)
    )
    assert response.status_code == 200

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert detail["last_card_index"] == 3
    assert detail["last_position"] is None  # an index-only save (older client) has no anchor


def test_position_anchor_by_group_id_and_part_round_trips(client):
    token = _register(client, "student8b@example.com")
    document_id = _save_document(client, token, content_hash="position-anchor-hash").get_json()["document"]["id"]

    anchor = {"kind": "card", "group_id": "card-group-1", "part_number": 2}
    response = client.patch(
        f"/api/documents/{document_id}/position",
        json={"last_card_index": 4, "position": anchor},
        headers=_auth(token),
    )
    assert response.status_code == 200

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert detail["last_card_index"] == 4
    assert detail["last_position"] == anchor

    client.post(f"/api/documents/{document_id}/reset", headers=_auth(token))
    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert detail["last_position"] is None  # reset clears the anchor along with the index


def test_malformed_position_anchor_is_rejected(client):
    token = _register(client, "student8c@example.com")
    document_id = _save_document(client, token, content_hash="position-bad-anchor").get_json()["document"]["id"]

    for bad in (
        {"kind": "card", "group_id": "card-group-1"},  # no part_number
        {"kind": "card", "group_id": "", "part_number": 1},
        {"kind": "quiz_check"},  # no topic_id
        {"kind": "something_else", "topic_id": "topic-1"},
        "card-group-1",
    ):
        response = client.patch(
            f"/api/documents/{document_id}/position",
            json={"last_card_index": 1, "position": bad},
            headers=_auth(token),
        )
        assert response.status_code == 400, bad


# ---------------------------------------------------------------------------
# Delete removes all progress too
# ---------------------------------------------------------------------------


def test_delete_document_removes_its_progress_and_position(client):
    token = _register(client, "student9@example.com")
    document_id = _save_document(client, token, content_hash="delete-hash").get_json()["document"]["id"]

    client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "got_it"},
        headers=_auth(token),
    )
    client.patch(f"/api/documents/{document_id}/position", json={"last_card_index": 1}, headers=_auth(token))

    delete_response = client.delete(f"/api/documents/{document_id}", headers=_auth(token))
    assert delete_response.status_code == 200

    conn = sqlite3.connect(flask_app_module.DB_PATH)
    counts = {
        "documents": conn.execute("SELECT COUNT(*) FROM documents WHERE id = ?", (document_id,)).fetchone()[0],
        "document_cards": conn.execute(
            "SELECT COUNT(*) FROM document_cards WHERE document_id = ?", (document_id,)
        ).fetchone()[0],
        "card_progress": conn.execute(
            "SELECT COUNT(*) FROM card_progress WHERE document_id = ?", (document_id,)
        ).fetchone()[0],
        "document_position": conn.execute(
            "SELECT COUNT(*) FROM document_position WHERE document_id = ?", (document_id,)
        ).fetchone()[0],
    }
    conn.close()
    assert counts == {"documents": 0, "document_cards": 0, "card_progress": 0, "document_position": 0}

    assert client.get(f"/api/documents/{document_id}", headers=_auth(token)).status_code == 404


# ---------------------------------------------------------------------------
# Ownership: endpoints reject other users' documents
# ---------------------------------------------------------------------------


def test_other_users_document_is_not_accessible(client):
    owner_token = _register(client, "owner@example.com")
    other_token = _register(client, "other@example.com")
    document_id = _save_document(client, owner_token, content_hash="owner-hash").get_json()["document"]["id"]

    assert client.get(f"/api/documents/{document_id}", headers=_auth(other_token)).status_code == 404
    assert (
        client.patch(f"/api/documents/{document_id}", json={"title": "Hijacked"}, headers=_auth(other_token)).status_code
        == 404
    )
    assert client.delete(f"/api/documents/{document_id}", headers=_auth(other_token)).status_code == 404
    assert (
        client.patch(
            f"/api/documents/{document_id}/progress",
            json={"group_id": "card-group-1", "status": "got_it"},
            headers=_auth(other_token),
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/documents/{document_id}/position", json={"last_card_index": 1}, headers=_auth(other_token)
        ).status_code
        == 404
    )

    # The owner's data was untouched by the rejected attempts.
    detail = client.get(f"/api/documents/{document_id}", headers=_auth(owner_token)).get_json()
    assert detail["title"] == "Cell Biology"
    assert detail["last_card_index"] == 0


# ---------------------------------------------------------------------------
# Rename, list
# ---------------------------------------------------------------------------


def test_rename_document(client):
    token = _register(client, "student10@example.com")
    document_id = _save_document(client, token, content_hash="rename-hash").get_json()["document"]["id"]

    response = client.patch(f"/api/documents/{document_id}", json={"title": "Renamed Title"}, headers=_auth(token))
    assert response.status_code == 200

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    assert detail["title"] == "Renamed Title"


def test_list_documents_includes_progress_counts(client):
    token = _register(client, "student11@example.com")
    document_id = _save_document(client, token, content_hash="list-hash").get_json()["document"]["id"]
    client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-1", "status": "got_it"},
        headers=_auth(token),
    )
    client.patch(
        f"/api/documents/{document_id}/progress",
        json={"group_id": "card-group-2", "status": "confused", "saved": True},
        headers=_auth(token),
    )

    response = client.get("/api/documents", headers=_auth(token))
    assert response.status_code == 200
    docs = response.get_json()
    listed = next(d for d in docs if d["id"] == document_id)
    assert listed["card_count"] == 2
    assert listed["understood_count"] == 1
    assert listed["confused_count"] == 1
    assert listed["saved_count"] == 1


# ---------------------------------------------------------------------------
# Old saved documents are re-packed on display (chunking/packing.py)
# ---------------------------------------------------------------------------


def test_old_saved_document_with_cont_group_is_repacked_on_read(client):
    from tests.test_packing import _old_enhancement, _old_software_evolution_topic
    import documents_store as docstore

    token = _register(client, "repack@example.com")
    topic = _old_software_evolution_topic()
    response = client.post(
        "/api/documents",
        json={"title": "SE", "source_type": "pptx", "layout": "slides", "content_hash": "old-se",
              "topics": [topic], "warnings": []},
        headers=_auth(token),
    )
    document_id = response.get_json()["document"]["id"]

    # progress, AI text and the resume position all point at the old "CONT..." group
    client.patch(f"/api/documents/{document_id}/progress",
                 json={"group_id": "card-group-9", "saved": True}, headers=_auth(token))
    client.patch(f"/api/documents/{document_id}/position",
                 json={"last_card_index": 3, "position": {"kind": "card", "group_id": "card-group-9", "part_number": 2}},
                 headers=_auth(token))
    conn = sqlite3.connect(flask_app_module.DB_PATH)
    docstore.save_enhancement_state(conn, document_id, _old_enhancement(),
                                    {"topic-1": [{"question": "Q?", "options": ["a", "b"], "answer_index": 0,
                                                  "explanation": "e", "group_id": "card-group-9"}]})
    conn.close()

    detail = client.get(f"/api/documents/{document_id}", headers=_auth(token)).get_json()
    topic_out = detail["topics"][0]

    assert len(topic_out["simplified_cards"]) == 1
    assert topic_out["simplified_cards"][0]["title"] == "SOFTWARE EVOLUTION"
    assert topic_out["simplified_cards"][0]["saved"] is True
    assert {c["group_id"] for c in topic_out["cards"]} == {"card-group-8"}
    assert topic_out["quick_check"][0]["group_id"] == "card-group-8"
    assert detail["last_position"] is not None
    assert detail["last_position"]["group_id"] == "card-group-8"
