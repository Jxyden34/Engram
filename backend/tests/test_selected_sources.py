import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
import httpx
from fastapi import HTTPException

from app import connectors, source_auth as auth, source_sync as sync
from app.config import settings
from app.database import connect, current_project_id, project_scope


@pytest.fixture
def project(monkeypatch):
    slug = "src-" + uuid4().hex
    with connect() as conn:
        project_id = str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'Sources') RETURNING id", (slug,)).fetchone()["id"])
        uid = str(conn.execute("INSERT INTO users(username,password_hash,is_admin) VALUES (%s,'test',true) RETURNING id", (slug,)).fetchone()["id"])
    monkeypatch.setattr(connectors, "_google_encryption_key", lambda: b"k"*32)
    for client in auth.URLS:
        monkeypatch.setattr(settings(), client+"_client_id", "demo")
        monkeypatch.setattr(settings(), client+"_client_secret", "fixture")
    with project_scope(project_id):
        try:
            yield SimpleNamespace(actor="test", user_id=uid)
        finally:
            with connect() as conn:
                for table in ("connectors", "documents", "audit_log"):
                    conn.execute(f"DELETE FROM {table} WHERE project_id=%s", (project_id,))
                conn.execute("DELETE FROM users WHERE id=%s", (uid,))
                conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))


@pytest.mark.parametrize("kind", list(auth.PROVIDERS))
def test_readonly_pkce_rotation_project_and_disconnect(project, kind, monkeypatch):
    data = {"target":"abc","drive":"d1"}
    def begin():
        query = parse_qs(urlsplit(auth.start(kind, data, project, "session")).query)
        if kind != "notion":
            assert query["code_challenge_method"] == ["S256"]
            assert auth.PROVIDERS[kind][1] in query["scope"][0]
            assert all(word not in query["scope"][0].lower() for word in ("write","delete","send"))
        return query["state"][0]
    state = begin()
    with project_scope(str(uuid4())), pytest.raises(HTTPException):
        auth.finish(kind, state, "code", project, "session")
    with pytest.raises(HTTPException):
        auth.finish(kind, state, "code", project, "session")
    with pytest.raises(HTTPException):
        auth.finish(kind, begin(), "code", project, "different")
    state = begin()
    def exchange(url, **kwargs):
        payload = kwargs.get("data") or kwargs.get("json")
        assert url == auth.URLS[auth.PROVIDERS[kind][0]][1]
        if payload["grant_type"] == "authorization_code":
            assert payload.get("code_verifier") or kind == "notion"
        else:
            assert payload["refresh_token"] == "first-private"
        return httpx.Response(200, request=httpx.Request("POST",url),
            json={"access_token":"short-lived", "scope":auth.PROVIDERS[kind][1],
                  "refresh_token":"rotated-private" if "refresh_token" in payload else "first-private"})
    monkeypatch.setattr(httpx, "post", exchange)
    cid = auth.finish(kind, state, "code", project, "session")
    with connect() as conn:
        row = conn.execute("SELECT * FROM connectors WHERE id=%s", (cid,)).fetchone()
        assert "first-private" not in str(row)
        assert "credential_ciphertext" not in connectors.list_connectors()[0]
        assert auth.access(row) == "short-lived"
        rotated = conn.execute("SELECT credential_ciphertext FROM connectors WHERE id=%s", (cid,)).fetchone()
        assert "rotated-private" in connectors._decrypt_google_token(rotated["credential_ciphertext"], cid)
    connectors.delete_connector(cid)
    assert connectors.list_connectors() == []


@pytest.mark.parametrize("bad", ["", ".", "../notes","/root","./vault","test//sub","a/..","vault/.git","a\\b"])
def test_invalid_selection(bad):
    with pytest.raises(HTTPException):
        auth.selection("markdown", {"target":bad})


def test_markdown_mount_rejects_links(project, tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "ROOT", str(tmp_path))
    base = tmp_path / current_project_id()
    folder = base / "Notes"
    folder.mkdir(parents=True)
    doc = folder / "test.md"
    doc.write_text("test note")
    config = {"target":"Notes"}
    assert next(sync.markdown_items(config)).fetch() == b"test note"
    (base / "alias").symlink_to(folder)
    with pytest.raises(OSError):
        list(sync.markdown_items({"target":"alias"}))
    (folder / "copy.md").symlink_to(doc)
    with pytest.raises(ValueError):
        list(sync.markdown_items(config))


@pytest.mark.parametrize("kind", list(auth.PROVIDERS) + ["markdown"])
def test_second_sync_edit_move_failure_and_removal(project, kind, monkeypatch):
    config = auth.selection(kind, {"target":"Notes","drive":"d1"})
    with connect() as conn:
        connector = conn.execute("""INSERT INTO connectors(connector_type,name,config,created_by)
            VALUES (%s,'Demo',%s::jsonb,'test') RETURNING *""", (kind, json.dumps(config))).fetchone()
    def store(raw, filename, *args, **kwargs):
        assert kwargs["source_type"] == kind and kwargs["source_metadata"]["target"] == "Notes"
        with connect() as conn:
            return conn.execute("""INSERT INTO documents(filename,object_key,byte_size,sha256,uploaded_by)
                VALUES (%s,%s,%s,'test','test') RETURNING id""", (filename,uuid4().hex,len(raw))).fetchone()
    monkeypatch.setattr(connectors, "store_bytes", store)
    source = sync.Source("item", "Note", "v1", None, lambda: b"first")
    items = [source]
    monkeypatch.setattr(sync, "sources", lambda *a: iter(items))
    def run():
        counts = dict(changed=0,skipped=0,seen=0)
        sync.sync(connector, "run", counts)
        return counts["changed"]
    assert run() == 1
    source.fetch = lambda: pytest.fail("unchanged file downloaded")
    assert run() == 0
    source.revision,source.title,source.fetch = "v2","Renamed",lambda: b"updated"
    assert run() == 1
    source.url = "https://example.org/new"
    assert run() == 0
    with connect() as conn:
        assert conn.execute("SELECT count(*) n FROM documents WHERE deleted_at IS NULL").fetchone()["n"] == 1
        assert conn.execute("SELECT external_url FROM connector_items").fetchone()["external_url"] == source.url
    def interrupted(*args):
        raise RuntimeError("private provider failure")
    with monkeypatch.context() as patch:
        patch.setattr(sync, "sources", interrupted)
        with pytest.raises(RuntimeError):
            run()
    with connect() as conn:
        assert conn.execute("SELECT count(*) n FROM documents WHERE deleted_at IS NULL").fetchone()["n"] == 1
    items.clear()
    assert run() == 1
    assert run() == 0
    with connect() as conn:
        assert not conn.execute("SELECT id FROM documents WHERE deleted_at IS NULL").fetchall()
        assert not conn.execute("SELECT id FROM memories").fetchall()


def test_provider_payloads(monkeypatch):
    cfg = {"target":"explicit","drive":"d1"}
    def request(method, url, token, **kw):
        assert token == "access"
        if kw.get("raw"):
            return b"example"
        if "/mailFolders/explicit/messages" in url:
            assert "receivedDateTime ge " in kw["params"]["$filter"]
            return {"value":[{"id":"msg","subject":"title","receivedDateTime":"today",
                              "body":{"contentType":"html","content":"<b>example</b>"}}]}
        if "/calendars/explicit/calendarView" in url:
            assert "endDateTime" in kw["params"]
            return {"value":[{"id":"occurrence","seriesMasterId":"example"},{"id":"skip","isCancelled":True}]}
        if "onenote/sections/explicit/pages" in url:
            return {"value":[{"id":"note","lastModifiedDateTime":"today"}]}
        if "/items/explicit/children" in url:
            return {"value":[{"id":"one","name":"file.md","file":{},"eTag":"e"}]}
        if url == sync.GOOGLE:
            assert "'explicit' in parents" in kw["params"]["q"]
            return {"files":[{"id":"drive","version":2,"name":"file.txt","mimeType":"text/plain"}]}
        if "list_folder" in url:
            assert kw["json"]["path"] == "/explicit"
            return {"entries":[{".tag":"file","id":"file","name":"file.txt","rev":"1"}],"has_more":False}
        if "/pages/explicit" in url:
            return {"id":"note","last_edited_time":"today","properties":{}}
        if "/blocks/explicit/children" in url:
            return {"results":[{"type":"paragraph","paragraph":{"rich_text":[{"plain_text":"example"}]}}],"has_more":False}
        pytest.fail(url)
    monkeypatch.setattr(sync,"request",request)
    monkeypatch.setattr(auth,"access",lambda _: "access")
    for kind in auth.PROVIDERS:
        [item] = list(sync.sources(kind,cfg,{}))
        assert b"example" in item.fetch()

def _queued_run(cid):
    with connect() as conn:
        return str(conn.execute("INSERT INTO connector_sync_runs(connector_id) VALUES (%s) RETURNING id",
                                (cid,)).fetchone()["id"])


def test_gmail_reconnect_preserves_history_and_pause(project, monkeypatch):
    monkeypatch.setattr(connectors, "_google_client_credentials", lambda _: ("client", "secret"))
    monkeypatch.setattr(httpx, "post", lambda url, data, **kw: httpx.Response(200, json={
        "access_token": "access", "refresh_token": data["code"], "scope": connectors.GMAIL_SCOPE}))
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(200, json={"emailAddress":"Test@Example.invalid"}))
    pid = current_project_id()

    def authorize(token, query="is:starred"):
        with project_scope(pid):
            url = connectors.start_gmail_oauth({"query":query}, project.actor, project.user_id, "session")
            state = parse_qs(urlsplit(url).query)["state"][0]
            return connectors.finish_gmail_oauth(state, token, "session")[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(authorize, ["token1", "token2"])
    assert first == second
    run = _queued_run(first)
    connectors.update_connector(first, {"enabled": False, "name":"Personal", "schedule_minutes":720})
    assert authorize("replacement") == first
    with pytest.raises(HTTPException) as blocked:
        connectors.queue_sync(first)
    assert blocked.value.status_code == 409
    monkeypatch.setattr(connectors, "_sync_gmail", lambda *a: pytest.fail("paused sync executed"))
    connectors.sync_connector.__wrapped__(first, run)
    with connect() as conn:
        row = conn.execute("SELECT * FROM connectors WHERE id=%s", (first,)).fetchone()
        assert row["name"] == "Personal" and row["schedule_minutes"] == 720 and not row["enabled"]
        assert connectors._decrypt_google_token(row["credential_ciphertext"], first) == "replacement"
        assert conn.execute("SELECT status FROM connector_sync_runs WHERE id=%s", (run,)).fetchone()["status"] == "failed"
    assert authorize("different", "is:important") != first
    with project_scope(str(uuid4())):
        assert not connectors.list_connectors()


@pytest.mark.parametrize("kind", [*auth.PROVIDERS, "gmail", "google_calendar"])
def test_rejected_refresh_pauses_only_definitive_failures(project, monkeypatch, kind):
    cid = str(uuid4())
    token = "never-display-this"
    raw = token if kind in connectors.GOOGLE_CONNECTORS else json.dumps({"refresh": token})
    with connect() as conn:
        conn.execute("""INSERT INTO connectors(id,connector_type,name,config,created_by,credential_ciphertext)
                        VALUES (%s,%s,'Source',%s::jsonb,'test',%s)""",
                     (cid,kind,json.dumps({"target":"abc","drive":"d1","email_address":"user@example.invalid"}),
                      connectors._encrypt_google_token(raw,cid)))
    for status, enabled in [(503, True), (400, False)]:
        def reject(url, **kw):
            return httpx.Response(status, request=httpx.Request("POST",url),
                                  json={"error":"invalid_grant","error_description":token})
        monkeypatch.setattr(httpx, "post", reject)
        run = _queued_run(cid)
        with pytest.raises(RuntimeError) as error:
            connectors.sync_connector.__wrapped__(cid, run)
        with connect() as conn:
            row = conn.execute("SELECT enabled,last_error FROM connectors WHERE id=%s", (cid,)).fetchone()
            result = conn.execute("SELECT status,error_message FROM connector_sync_runs WHERE id=%s", (run,)).fetchone()
        assert row["enabled"] is enabled and result["status"] == "failed"
        assert token not in str(error.value) + str(row) + str(result)
        if not enabled:
            assert "Reconnect" in row["last_error"]
