import os
import sys
import tempfile
import uuid

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import app as flask_app_module  # noqa: E402

flask_app_module.app.config["TESTING"] = True


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def _unique(prefix):
    return f"{prefix} {uuid.uuid4().hex[:8]}"


def _register(client):
    response = client.post(
        "/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    )
    assert response.status_code == 201, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _create_topic(client, auth, name=None):
    response = client.post("/topics", json={"name": name or _unique("Topic")}, headers=auth)
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def _my_topics(client, auth, state=None):
    url = "/me/topics" + (f"?state={state}" if state else "")
    response = client.get(url, headers=auth)
    assert response.status_code == 200
    return response.get_json()["topics"]


def _save_document(client, auth, **extra):
    return client.post(
        "/api/documents",
        json={
            "title": "Notes",
            "source_type": "txt",
            "layout": "document",
            "content_hash": uuid.uuid4().hex,
            "topics": [],
            "warnings": [],
            **extra,
        },
        headers=auth,
    )


def test_requires_login(client):
    assert client.get("/me/topics").status_code == 401


def test_new_learner_pursues_nothing_and_attempts_dont_auto_add(client):
    auth = _register(client)
    _create_topic(client, auth)  # exists in the catalogue, but not chosen
    assert _my_topics(client, auth) == []


def test_pursue_existing_topic_and_readding_is_idempotent(client):
    auth = _register(client)
    topic = _create_topic(client, auth)

    first = client.post("/me/topics", json={"topic_id": topic["id"]}, headers=auth)
    assert first.status_code == 201 and first.get_json()["added"] is True

    client.patch(f"/me/topics/{topic['id']}", json={"state": "paused"}, headers=auth)
    again = client.post("/me/topics", json={"topic_id": topic["id"]}, headers=auth)
    assert again.status_code == 200 and again.get_json()["added"] is False

    [mine] = _my_topics(client, auth)
    assert mine["topic_id"] == topic["id"]
    assert mine["state"] == "paused"  # re-adding never silently un-pauses
    assert mine["status"] == "not_started" and mine["mastery"] is None


def test_create_by_name_reuses_existing_topic_case_insensitively(client):
    auth = _register(client)
    name = _unique("Organic Chemistry")
    existing = _create_topic(client, auth, name)

    response = client.post("/me/topics", json={"name": "  " + name.upper() + " "}, headers=auth)
    assert response.status_code == 201
    assert response.get_json()["topic"]["id"] == existing["id"]


def test_create_by_name_makes_new_topic(client):
    auth = _register(client)
    name = _unique("Linear Algebra")
    response = client.post("/me/topics", json={"name": name}, headers=auth)
    assert response.status_code == 201
    assert [t["name"] for t in _my_topics(client, auth)] == [name]


def test_invalid_inputs_are_rejected(client):
    auth = _register(client)
    assert client.post("/me/topics", json={"name": "   "}, headers=auth).status_code == 400
    assert client.post("/me/topics", json={"topic_id": 999999}, headers=auth).status_code == 400
    assert client.post("/me/topics", json={"topic_id": True}, headers=auth).status_code == 400

    topic = _create_topic(client, auth)
    client.post("/me/topics", json={"topic_id": topic["id"]}, headers=auth)
    for bad in ({"state": "archived"}, {"pinned": "yes"}, {"goal_mastery": 1.5}, {"target_date": "next week"}):
        assert client.patch(f"/me/topics/{topic['id']}", json=bad, headers=auth).status_code == 400


def test_update_filter_pin_and_order(client):
    auth = _register(client)
    a, b, c = (_create_topic(client, auth) for _ in range(3))
    for topic in (a, b, c):
        client.post("/me/topics", json={"topic_id": topic["id"]}, headers=auth)

    assert [t["topic_id"] for t in _my_topics(client, auth)] == [a["id"], b["id"], c["id"]]

    client.put("/me/topics/order", json={"topic_ids": [c["id"], a["id"], b["id"]]}, headers=auth)
    assert [t["topic_id"] for t in _my_topics(client, auth)] == [c["id"], a["id"], b["id"]]

    response = client.patch(
        f"/me/topics/{b['id']}",
        json={"pinned": True, "goal_mastery": 0.8, "target_date": "2026-12-20"},
        headers=auth,
    )
    assert response.status_code == 200
    first = _my_topics(client, auth)[0]
    assert first["topic_id"] == b["id"] and first["pinned"] is True
    assert first["goal_mastery"] == 0.8 and first["target_date"] == "2026-12-20"

    client.patch(f"/me/topics/{a['id']}", json={"state": "completed"}, headers=auth)
    assert [t["topic_id"] for t in _my_topics(client, auth, "completed")] == [a["id"]]
    assert a["id"] not in [t["topic_id"] for t in _my_topics(client, auth, "active")]


def test_remove_is_per_learner(client):
    alice, bob = _register(client), _register(client)
    topic = _create_topic(client, alice)
    client.post("/me/topics", json={"topic_id": topic["id"]}, headers=alice)
    client.post("/me/topics", json={"topic_id": topic["id"]}, headers=bob)

    assert client.delete(f"/me/topics/{topic['id']}", headers=alice).status_code == 200
    assert client.delete(f"/me/topics/{topic['id']}", headers=alice).status_code == 404
    assert _my_topics(client, alice) == []
    assert len(_my_topics(client, bob)) == 1


def test_upload_filed_under_topic_and_topic_added_to_list(client):
    auth = _register(client)
    topic = _create_topic(client, auth)

    response = _save_document(client, auth, topic_id=topic["id"])
    assert response.status_code == 201
    document = response.get_json()["document"]
    assert document["topic_id"] == topic["id"] and document["topic_name"] == topic["name"]

    [mine] = _my_topics(client, auth)
    assert mine["topic_id"] == topic["id"] and mine["document_count"] == 1

    listed = client.get("/api/documents", headers=auth).get_json()
    assert listed[0]["topic_name"] == topic["name"]


def test_upload_without_topic_and_refile_later(client):
    auth = _register(client)
    document = _save_document(client, auth).get_json()["document"]
    assert document["topic_id"] is None
    assert _my_topics(client, auth) == []

    topic = _create_topic(client, auth)
    response = client.patch(f"/api/documents/{document['id']}", json={"topic_id": topic["id"]}, headers=auth)
    assert response.status_code == 200
    assert _my_topics(client, auth)[0]["document_count"] == 1

    client.patch(f"/api/documents/{document['id']}", json={"topic_id": None}, headers=auth)
    assert _my_topics(client, auth)[0]["document_count"] == 0  # unfiling keeps the topic on the list

    bad = client.patch(f"/api/documents/{document['id']}", json={"topic_id": 999999}, headers=auth)
    assert bad.status_code == 400


def test_cannot_file_someone_elses_document(client):
    alice, bob = _register(client), _register(client)
    document = _save_document(client, alice).get_json()["document"]
    topic = _create_topic(client, bob)
    response = client.patch(f"/api/documents/{document['id']}", json={"topic_id": topic["id"]}, headers=bob)
    assert response.status_code == 404
