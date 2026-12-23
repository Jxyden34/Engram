"""Release regression tests using actual API routes and synthetic CI-only rows.

Run only on the disposable CI database; no production endpoint is contacted.
"""
import os
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ENGRAM_RELEASE_TEST_ISOLATED") != "1",
    reason="requires an explicitly disposable Engram CI database",
)


@pytest.fixture
def release_client(monkeypatch):
    from app.config import settings

    cfg = settings()
    db = urlsplit(cfg.database_url)
    redis = urlsplit(cfg.redis_url)
    # No DSN, credential, or external endpoint is accepted from test fixtures.
    assert db.hostname == "127.0.0.1" and db.path == "/engram"
    assert db.port == 5432 and not db.query
    assert redis.hostname == "127.0.0.1" and redis.port == 6379
    assert cfg.public_host == "localhost"

    from fastapi.testclient import TestClient
    from app import memories
    from app.database import connect, project_scope
    from app.main import app
    from app.security import hash_password

    vector = "[" + ",".join(["1"] + ["0"] * 383) + "]"
    monkeypatch.setattr(memories, "embed_literal", lambda _: vector)
    monkeypatch.setattr(memories, "_queue_enrichment", lambda *_: None)
    username = "release-" + uuid4().hex[:12]
    password = uuid4().hex
    project_id = user_id = None
    client = TestClient(app, base_url="http://localhost", client=("192.0.2.231", 50000))
    try:
        with connect() as conn:
            user_id = conn.execute(
                "INSERT INTO users(username,password_hash,is_admin) VALUES (%s,%s,true) RETURNING id",
                (username, hash_password(password)),
            ).fetchone()["id"]
            project_id = str(conn.execute(
                "INSERT INTO projects(slug,name,created_by) VALUES (%s,%s,%s) RETURNING id",
                (username, "Release fixture", user_id),
            ).fetchone()["id"])
            conn.commit()
        login = client.post("/api/v1/mobile/login", json={"username": username, "password": password})
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["token"], "X-Engram-Project": project_id}
        yield client, headers
    finally:
        client.close()
        if project_id:
            with project_scope(project_id), connect() as conn:
                conn.execute("DELETE FROM memory_lifecycle_actions WHERE project_id=%s", (project_id,))
                conn.execute("DELETE FROM memory_versions WHERE project_id=%s", (project_id,))
                conn.execute("DELETE FROM memories WHERE project_id=%s", (project_id,))
                conn.execute("DELETE FROM audit_log WHERE actor=%s", ("user:" + username,))
                conn.commit()
            with connect() as conn:
                conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
                conn.commit()
        if user_id:
            with connect() as conn:
                conn.execute("DELETE FROM users WHERE id=%s", (user_id,))
                conn.execute("DELETE FROM audit_log WHERE actor=%s", ("user:" + username,))
                conn.commit()


def _create(client, headers, title, content, importance=5):
    response = client.post("/api/v1/memories", headers=headers, json={
        "title": title, "content": content, "importance": importance,
        "tags": ["release-fixture"],
    })
    assert response.status_code == 201, response.text
    row = response.json()
    UUID(row["id"])
    assert row["content"] == content
    return row


def _list(client, headers, limit, offset):
    response = client.get("/api/v1/memories", headers=headers, params={
        "limit": limit, "offset": offset, "tag": "release-fixture",
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_release_pagination_extents(release_client):
    client, headers = release_client
    # Distinct importance yields deterministic score order; no intervening writes or gets.
    ids = [
        _create(client, headers, f"Fixture {i}", f"Content {i}", i)["id"]
        for i in range(1, 6)
    ][::-1]
    pages = [_list(client, headers, 2, offset) for offset in (0, 2, 4, 6)]
    assert [len(page) for page in pages] == [2, 2, 1, 0]
    assert [row["id"] for page in pages for row in page] == ids
    assert [row["id"] for row in _list(client, headers, 200, 0)] == ids
    assert [row["id"] for row in _list(client, headers, 0, -1)] == ids[:1]


def test_release_duplicate_post_contract(release_client):
    client, headers = release_client
    # Current REST create is not idempotent; explicit repeated writes are separate
    # records. Do not silently drop content or claim server-side deduplication.
    a = _create(client, headers, "Same title", "Same content")
    b = _create(client, headers, "Same title", "Same content")
    assert a["id"] != b["id"]
    rows = _list(client, headers, 50, 0)
    assert {row["id"] for row in rows} == {a["id"], b["id"]}
    assert all(row["content"] == "Same content" for row in rows)


def test_release_versions_preserve_previous_content(release_client):
    client, headers = release_client
    row = _create(client, headers, "History", "Original")
    path = "/api/v1/memories/" + row["id"]
    for value in ("Revision two", "Revision three"):
        update = client.patch(path, headers=headers, json={"content": value, "reason": value})
        assert update.status_code == 200, update.text
        assert update.json()["id"] == row["id"]
        assert update.json()["content"] == value

    def versions():
        response = client.get(path + "/versions", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    first = versions()
    assert [entry["version_no"] for entry in first] == [2, 1]
    assert [entry["snapshot"]["content"] for entry in first] == ["Revision two", "Original"]
    assert [entry["reason"] for entry in first] == ["Revision three", "Revision two"]
    assert versions() == first
    current = client.get(path, headers=headers)
    assert current.status_code == 200
    assert current.json()["content"] == "Revision three"


def test_release_archive_and_restore_preserve_content(release_client):
    client, headers = release_client
    row = _create(client, headers, "Restore fixture", "Recover me")
    path = "/api/v1/memories/" + row["id"] + "/archive"
    archived = client.post(path, headers=headers, json={
        "archived": True, "expected_updated_at": row["updated_at"], "reason": "Release fixture",
    })
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived_at"] is not None
    assert _list(client, headers, 50, 0) == []
    restored = client.post(path, headers=headers, json={
        "archived": False, "expected_updated_at": archived.json()["updated_at"], "reason": "Restore fixture",
    })
    assert restored.status_code == 200, restored.text
    assert restored.json()["id"] == row["id"]
    assert restored.json()["archived_at"] is None
    assert restored.json()["content"] == "Recover me"
    assert [item["id"] for item in _list(client, headers, 50, 0)] == [row["id"]]
