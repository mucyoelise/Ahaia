import base64
import io
import os
import sqlite3
import sys
import tempfile
import uuid

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ.setdefault("DB_PATH", _tmp_db_path)

import app as flask_app_module  # noqa: E402
import documents_store  # noqa: E402
import profiles  # noqa: E402


@pytest.fixture
def client():
    return flask_app_module.app.test_client()


def _register(client, **names):
    email = f"{uuid.uuid4().hex}@example.com"
    response = client.post("/auth/register", json={"email": email, "password": "testpass123", **names})
    assert response.status_code == 201
    body = response.get_json()
    return email, {"Authorization": f"Bearer {body['token']}"}, body["user"]


def _image(size=(600, 300), color="red", fmt="PNG", mode="RGB", **save):
    output = io.BytesIO()
    Image.new(mode, size, color).save(output, fmt, **save)
    return output.getvalue()


def _upload(client, headers, data, name="me.png"):
    return client.put("/auth/me/photo", data={"photo": (io.BytesIO(data), name)}, headers=headers)


def _stored(user):
    prefix = "data:image/jpeg;base64,"
    assert user["photo"].startswith(prefix)
    return Image.open(io.BytesIO(base64.b64decode(user["photo"][len(prefix):])))


def test_names_given_at_sign_up_come_back_on_login(client):
    email, _, user = _register(client, first_name="  Aline ", last_name="Uwase   Keza")
    assert (user["first_name"], user["last_name"], user["photo"]) == ("Aline", "Uwase Keza", None)
    login = client.post("/auth/login", json={"email": email, "password": "testpass123"})
    assert login.get_json()["user"] == user


def test_sign_up_rejects_a_too_long_name_without_creating_the_account(client):
    payload = {"email": f"{uuid.uuid4().hex}@example.com", "password": "testpass123"}
    assert client.post("/auth/register", json={**payload, "first_name": "x" * 51}).status_code == 400
    assert client.post("/auth/register", json=payload).status_code == 201


def test_existing_user_can_change_name(client):
    _, headers, user = _register(client)
    assert user["first_name"] is None
    response = client.put("/auth/me", json={"first_name": "Éric", "last_name": ""}, headers=headers)
    assert response.status_code == 200
    me = client.get("/auth/me", headers=headers).get_json()
    assert (me["first_name"], me["last_name"]) == ("Éric", None)


@pytest.mark.parametrize("payload", [{}, [], {"first_name": "   "}, {"first_name": 5}, {"first_name": "x" * 51}])
def test_invalid_name_change_leaves_the_name(client, payload):
    _, headers, _ = _register(client, first_name="Aline")
    assert client.put("/auth/me", json=payload, headers=headers).status_code == 400
    assert client.get("/auth/me", headers=headers).get_json()["first_name"] == "Aline"


def test_photo_is_stored_small_and_only_for_its_owner(client):
    email, headers, _ = _register(client)
    _, other_headers, _ = _register(client)
    response = _upload(client, headers, _image())
    assert response.status_code == 200
    assert _stored(response.get_json()).size == (256, 256)
    login = client.post("/auth/login", json={"email": email, "password": "testpass123"}).get_json()
    assert login["user"]["photo"] == response.get_json()["photo"]
    assert client.get("/auth/me", headers=other_headers).get_json()["photo"] is None

    assert client.delete("/auth/me/photo", headers=headers).get_json()["photo"] is None


def test_photo_metadata_is_dropped_and_transparency_becomes_white(client):
    _, headers, _ = _register(client)
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    stored = _stored(_upload(client, headers, _image(fmt="JPEG", exif=exif)).get_json())
    assert not stored.getexif()

    stored = _stored(_upload(client, headers, _image(mode="RGBA", color=(0, 0, 0, 0))).get_json())
    assert min(stored.getpixel((128, 128))) > 250


def test_bad_photos_are_refused_and_keep_the_old_one(client, monkeypatch):
    _, headers, _ = _register(client)
    before = _upload(client, headers, _image()).get_json()["photo"]
    assert _upload(client, headers, b"<svg onload=alert(1)>", "me.png").status_code == 400
    assert _upload(client, headers, _image()[:60]).status_code == 400
    assert _upload(client, headers, b"x" * (profiles.MAX_PHOTO_BYTES + 1)).status_code == 400
    assert client.put("/auth/me/photo", headers=headers).status_code == 400
    monkeypatch.setattr(profiles, "MAX_PHOTO_PIXELS", 100)
    assert _upload(client, headers, _image()).status_code == 400
    assert client.get("/auth/me", headers=headers).get_json()["photo"] == before


def test_profile_changes_need_a_login(client):
    assert client.put("/auth/me", json={"first_name": "A"}).status_code == 401
    assert _upload(client, {}, _image()).status_code == 401
    assert client.delete("/auth/me/photo").status_code == 401


def test_accounts_from_before_names_existed_are_kept():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, password_hash TEXT, created_at TEXT)")
    conn.execute("INSERT INTO users VALUES (2, 'old@example.com', 'hash', '2026-10-20')")
    for _ in range(2):  # every server start runs it
        profiles.init_profile_columns(conn, documents_store._ensure_column)
    assert profiles.public_user(conn, 2) == {
        "id": 2, "email": "old@example.com", "created_at": "2026-10-20",
        "first_name": None, "last_name": None, "photo": None, "is_admin": False,
    }
    conn.close()
