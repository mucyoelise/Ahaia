import io
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Point the app at a throwaway DB before importing it, so running these tests
# never touches the real backend/quiz_app.db used by the dev server. The
# extract endpoint itself never reads/writes the database, but importing
# app.py always runs init_db() once as a side effect.
_tmp_db_fd, _tmp_db_path = tempfile.mkstemp(suffix=".db")
os.close(_tmp_db_fd)
os.environ["DB_PATH"] = _tmp_db_path

import app as flask_app_module  # noqa: E402

flask_app_module.app.config["TESTING"] = True


@pytest.fixture()
def client():
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def test_extract_route_rejects_missing_file(client):
    response = client.post("/api/documents/extract", data={})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "no_file"


def test_extract_route_rejects_unsupported_type(client):
    data = {"file": (io.BytesIO(b"hello world"), "notes.xlsx")}
    response = client.post("/api/documents/extract", data=data, content_type="multipart/form-data")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "unsupported_type"


def test_extract_route_accepts_markdown_file(client):
    content = "# Title\n\nSome paragraph text.\n"
    data = {"file": (io.BytesIO(content.encode("utf-8")), "notes.md")}
    response = client.post("/api/documents/extract", data=data, content_type="multipart/form-data")

    assert response.status_code == 201
    body = response.get_json()
    assert body["source_type"] == "md"
    assert body["title"] == "Title"
    assert len(body["blocks"]) == 2
