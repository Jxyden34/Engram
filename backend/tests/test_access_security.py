"""Permission and deleted-data regressions using disposable project records."""
import json
from uuid import uuid4
from unittest.mock import patch

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from app.database import connect, project_scope
from app.security import Principal, client_ip
from app import memories, main


@pytest.fixture
def records():
    name='access-'+uuid4().hex
    with connect() as conn:
        project=str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'Access security') RETURNING id",(name,)).fetchone()['id'])
        conn.commit()
    with project_scope(project),connect() as conn:
        memory=str(conn.execute("INSERT INTO memories(title,content,created_by,updated_by) VALUES ('Deleted title','Deleted private content','test','test') RETURNING id").fetchone()['id'])
        conn.execute("INSERT INTO memory_versions(memory_id,version_no,snapshot,actor) VALUES (%s,1,%s::jsonb,'test')",(memory,json.dumps({'content':'Deleted private content'})))
        other=str(conn.execute("INSERT INTO memories(title,content,supersedes_memory_id,created_by,updated_by) VALUES ('Visible title','Visible content',%s,'test','test') RETURNING id",(memory,)).fetchone()['id'])
        conn.execute("INSERT INTO memory_relations(from_memory_id,to_memory_id,relation_type,created_by) VALUES (%s,%s,'supports','test')",(memory,other))
        document=str(conn.execute("INSERT INTO documents(filename,object_key,byte_size,sha256,uploaded_by,status) VALUES ('private.txt',%s,1,'test','test','ready') RETURNING id",(name,)).fetchone()['id'])
        job=str(conn.execute("INSERT INTO document_memory_jobs(document_id,requested_by) VALUES (%s,'test') RETURNING id",(document,)).fetchone()['id'])
        candidate=str(conn.execute("INSERT INTO document_candidate_memories(job_id,document_id,title,content,source_excerpt,nearest_memory_id,comparison) VALUES (%s,%s,'Candidate','Extracted fact','Unapproved private source',%s,'related') RETURNING id",(job,document,memory)).fetchone()['id'])
        chat_job=str(conn.execute("INSERT INTO chat_import_jobs(source_document_id,requested_by) VALUES (%s,'test') RETURNING id",(document,)).fetchone()['id'])
        conversation=str(conn.execute("INSERT INTO chat_import_conversations(import_job_id,title,source_hash) VALUES (%s,'Private chat','test') RETURNING id",(chat_job,)).fetchone()['id'])
        chat_candidate=str(conn.execute("INSERT INTO candidate_memories(import_job_id,import_conversation_id,title,content,source_excerpt,nearest_memory_id,comparison) VALUES (%s,%s,'Chat candidate','Extracted chat fact','Unapproved chat source',%s,'related') RETURNING id",(chat_job,conversation,memory)).fetchone()['id'])
        conn.commit()
    try:
        yield dict(project=project,memory=memory,other=other,candidate=candidate,chat_candidate=chat_candidate)
    finally:
        with project_scope(project),connect() as conn:
            for table in ['api_keys','candidate_memories','chat_import_conversations','chat_import_jobs','document_candidate_memories','document_memory_jobs','documents','memory_relations','memory_versions','memories']:
                conn.execute('DELETE FROM '+table)
            conn.commit()
        with connect() as conn:
            conn.execute('DELETE FROM projects WHERE id=%s',(project,));conn.commit()


@pytest.fixture
def client(records,monkeypatch):
    principal=Principal('test',None,None,False,{'memory:read','memory:write'},'api_key',records['project'])
    monkeypatch.setattr('app.security.authenticate',lambda request:principal)
    monkeypatch.setattr(main,'authenticate',lambda request:principal)
    monkeypatch.setattr(main,'check_rate',lambda *args:None)
    monkeypatch.setattr(main.observability,'observe',lambda *args:None)
    return TestClient(main.app,base_url='http://localhost',headers={'Authorization':'Bearer test'}),principal


def test_knowledge_search_requires_opt_in_and_keeps_project_boundaries(records, client, monkeypatch):
    http, principal = client
    project = records["project"]
    term = "search" + uuid4().hex
    monkeypatch.setattr(main.intelligence, "search_memories", lambda *args, **kwargs: [])

    try:
        with project_scope(project), connect() as conn:
            conn.execute(
                """INSERT INTO entities(name,normalized_name,aliases,created_by,updated_by)
                   VALUES ('Visible entity',%s,ARRAY[%s],'test','test')""",
                (term, term),
            )
            conn.execute(
                "INSERT INTO events(title,description,created_by) VALUES ('Visible event',%s,'test')",
                (term,),
            )
            conn.commit()
        with connect() as conn:
            conn.execute(
                "INSERT INTO events(title,description,created_by) VALUES ('Other project event',%s,'test')",
                (term,),
            )
            conn.commit()

        assert http.post("/api/v1/search", json={"query": term}).json() == []
        response = http.post("/api/v1/search", json={"query": term, "include_knowledge": True})
        assert response.status_code == 200
        assert {result["title"] for result in response.json()} == {"Visible entity", "Visible event"}
        assert all(result["match_reasons"] for result in response.json())

        principal.scopes.remove("memory:read")
        assert http.post("/api/v1/search", json={"query": term, "include_knowledge": True}).status_code == 403
    finally:
        for project_id in (project, "00000000-0000-0000-0000-000000000001"):
            with project_scope(project_id), connect() as conn:
                conn.execute("DELETE FROM events WHERE description=%s", (term,))
                conn.execute("DELETE FROM entities WHERE normalized_name=%s", (term,))
                conn.commit()


def test_key_manager_cannot_issue_permissions_it_does_not_hold(client):
    http, principal = client
    principal.scopes.add("keys:admin")
    response = http.post("/api/v1/keys", json={"name": "limited", "scopes": ["oauth:admin"]})
    assert response.status_code == 400


def test_retention_review_is_project_scoped_and_leaves_memories_intact(records, client):
    http, principal = client
    project = records["project"]
    path = f"/api/v1/projects/{project}/retention"
    assert http.get(path).status_code == 403
    principal.is_admin = True
    principal.auth_type = "session"
    # This fixture's Bearer header skips CSRF while the authenticated principal
    # exercises the administrator-session boundary in the route.
    with project_scope(project), connect() as conn:
        conn.execute("UPDATE memories SET updated_at=now()-interval '60 days'")
        conn.execute("UPDATE memories SET pinned=true WHERE id=%s", (records["memory"],))
        conn.commit()
    assert http.put(path, json={"retention_days": 3}).status_code == 422
    assert http.put(path, json={"retention_days": 30}).json() == {"retention_days": 30}
    response = http.get(path)
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["candidates"]] == [records["other"]]
    with project_scope(project), connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM memories WHERE archived_at IS NOT NULL").fetchone()["n"] == 0
    assert http.put(path, json={"retention_days": None}).status_code == 200
    assert http.get(path).json() == {"retention_days": None, "candidates": []}


def test_screenshot_capture_checks_scope_and_image_dimensions(client, monkeypatch):
    http, principal = client
    image = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (1).to_bytes(4, "big") * 2 + b"\0" * 9
    files = {"file": ("screenshot.png", image, "image/png")}
    data = {"title": "Example"}
    assert http.post("/api/v1/capture/screenshot", files=files, data=data).status_code == 403
    principal.scopes.add("capture:write")
    large = image[:16] + (100_000).to_bytes(4, "big") * 2 + image[24:]
    assert http.post("/api/v1/capture/screenshot", files={"file": ("large.png", large)}, data=data).status_code == 415
    saved = []
    monkeypatch.setattr("app.capture.store_bytes", lambda *args, **kwargs: saved.append(kwargs) or {"id": "test"})
    response = http.post("/api/v1/capture/screenshot", files=files, data=data)
    assert response.status_code == 202
    assert saved[0]["source_type"] == "browser_capture"
    assert saved[0]["source_metadata"]["capture_type"] == "screenshot"


def test_rotate_key_preserves_project_and_permissions(records, client):
    from app.security import api_key_principal

    http, principal = client
    principal.scopes.add("keys:admin")
    initial = http.post("/api/v1/keys", json={"name": "rotation", "scopes": ["memory:read"]})
    assert initial.status_code == 201
    old = initial.json()
    principal.scopes.remove("memory:read")
    assert http.post(f"/api/v1/keys/{old['id']}/rotate").status_code == 403
    with project_scope(records["project"]):
        assert api_key_principal(old["token"]) is not None

    principal.scopes.add("memory:read")
    rotated = http.post(f"/api/v1/keys/{old['id']}/rotate")
    assert rotated.status_code == 200
    replacement = rotated.json()
    with project_scope(records["project"]):
        assert api_key_principal(old["token"]) is None
        replacement_principal = api_key_principal(replacement["token"])
        assert replacement_principal.project_id == records["project"]
        assert replacement_principal.scopes == {"memory:read"}
    assert http.post(f"/api/v1/keys/{old['id']}/rotate").status_code == 404


def test_import_source_scope_covers_lists_jobs_updates_and_review(records,client):
    http,p=client
    for family,key in [('documents','candidate'),('chatgpt','chat_candidate')]:
        prefix='/api/v1/imports/'+family
        for method,url,body in [('GET',prefix+'/candidates',None),('GET',prefix+'/jobs',None),('PATCH',prefix+'/candidates/'+records[key],{'title':'Changed'}),('POST',prefix+'/candidates/'+records[key]+'/accept',None),('POST',prefix+'/candidates/'+records[key]+'/reject',None)]:
            assert http.request(method,url,json=body).status_code==403,(method,url)
    p.scopes.add('document:read')
    for family in ['documents','chatgpt']:
        response=http.get('/api/v1/imports/'+family+'/candidates')
        assert response.status_code==200 and response.json()[0]['source_excerpt']
    p.scopes.remove('memory:read')
    assert http.get('/api/v1/imports/documents/candidates').status_code==403


def test_deleted_history_neighbours_and_nearest_content_obey_visibility(records,client):
    http,p=client
    url='/api/v1/memories/'+records['memory']
    assert http.get(url+'/versions').status_code==200
    with project_scope(records['project']),connect() as conn:
        conn.execute('UPDATE memories SET deleted_at=now() WHERE id=%s',(records['memory'],));conn.commit()
    assert http.get(url).status_code==404
    assert http.get(url+'/versions').status_code==404
    p.scopes.add('document:read')
    for family in ['documents','chatgpt']:
        rows=http.get('/api/v1/imports/'+family+'/candidates').json()
        assert len(rows)==1 and rows[0]['nearest_memory_content'] is None
    other=http.get('/api/v1/memories/'+records['other']).json()
    assert other['supersedes'] is None
    assert http.get('/api/v1/memories/'+records['other']+'/relations').json()==[]
    p.is_admin=True
    assert http.get(url+'/versions').json()[0]['snapshot']['content']=='Deleted private content'
    p.project_id='00000000-0000-0000-0000-000000000001'
    assert http.get(url+'/versions').status_code==404


def test_ip_identity_ignores_raw_forwarding_fields():
    request=Request({'type':'http','client':('198.51.100.40',1234),'headers':[(b'cf-connecting-ip',b'203.0.113.2'),(b'x-forwarded-for',b'203.0.113.3')]})
    assert client_ip(request)=='198.51.100.40'


def test_cors_preflight_and_rate_rejection_keep_protocol_semantics(monkeypatch):
    http=TestClient(main.app,base_url='http://localhost',raise_server_exceptions=False)
    for origin,expected in [(main.cfg.public_origin,200),('chrome-extension://'+'a'*32,200),('https://attacker.invalid',400)]:
        result=http.options('/api/v1/memories',headers={'Origin':origin,'Access-Control-Request-Method':'GET','Access-Control-Request-Headers':'Authorization, X-Engram-Project'})
        assert result.status_code==expected
        assert result.headers.get('access-control-allow-origin')==(origin if expected==200 else None)
    assert http.options('/api/v1/memories').status_code==401
    assert http.get('/api/v1/memories').status_code==401
    def reject(*args):raise HTTPException(429,'Too many requests',headers={'Retry-After':'30'})
    monkeypatch.setattr(main,'check_rate',reject)
    result=http.post('/api/v1/auth/login',json={'username':'nobody','password':'unused'})
    assert result.status_code==429 and result.headers['retry-after']=='30'

def test_deleted_comparison_hints_are_not_returned_updated_or_copied_to_memories(records,client,monkeypatch):
    from app import chatgpt_import as chat, document_memory_import as document
    http,p=client;p.scopes.add('document:read')
    with project_scope(records['project']),connect() as conn:
        for table in ['candidate_memories','document_candidate_memories']:
            conn.execute("UPDATE "+table+" SET source_excerpt='Original document evidence'||E'\nComparison hint: nearest-only-private-secret'")
        conn.execute('UPDATE memories SET deleted_at=now() WHERE id=%s',(records['memory'],));conn.commit()
    for module in [chat,document]:
        monkeypatch.setattr(module,'embed',lambda *args:[0.0]*384)
        monkeypatch.setattr(module,'_nearest_memory',lambda *args:None)
        monkeypatch.setattr(module,'_compare',lambda *args:('new',None))
    for family,key,module in [('chatgpt','chat_candidate',chat),('documents','candidate',document)]:
        path='/api/v1/imports/'+family+'/candidates'
        assert http.get(path).json()[0]['source_excerpt']=='Original document evidence'
        changed=http.patch(path+'/'+records[key],json={'title':'Reviewed candidate'})
        assert changed.status_code==200 and changed.json()['source_excerpt']=='Original document evidence'
        # Acceptance must not copy a stale persisted hint into permanent metadata.
        table='candidate_memories' if family=='chatgpt' else 'document_candidate_memories'
        with project_scope(records['project']),connect() as conn:
            conn.execute("UPDATE "+table+" SET source_excerpt='Original document evidence'||E'\nComparison hint: nearest-only-private-secret',nearest_memory_id=%s WHERE id=%s",(records['memory'],records[key]));conn.commit()
        captured=[]
        def create(payload,*args):captured.append(payload);return {'id':records['other']}
        monkeypatch.setattr(module,'create_memory',create)
        assert http.post(path+'/'+records[key]+'/accept').status_code==200
        assert captured[0]['metadata']['source_excerpt']=='Original document evidence'


def test_time_capsule_is_project_scoped_read_only_and_excludes_inactive(records, client):
    http, principal = client
    with project_scope(records["project"]), connect() as conn:
        # Neither archived nor superseded records should be surfaced.
        conn.execute(
            "UPDATE memories SET archived_at=now(), created_at=now()-interval '90 days' WHERE id=%s",
            (records["memory"],),
        )
        conn.execute(
            "UPDATE memories SET valid_to=now()-interval '1 day', created_at=now()-interval '90 days' WHERE id=%s",
            (records["other"],),
        )
        old_id = str(conn.execute(
            """INSERT INTO memories(title,content,created_by,updated_by,created_at)
               VALUES ('Old capsule','Still valid memory','test','test',now()-interval '45 days')
               RETURNING id"""
        ).fetchone()["id"])
        recent_id = str(conn.execute(
            """INSERT INTO memories(title,content,created_by,updated_by)
               VALUES ('New capsule','Recent memory','test','test')
               RETURNING id"""
        ).fetchone()["id"])
        conn.commit()

    response = http.get("/api/v1/memories/time-capsule")
    assert response.status_code == 200
    item = response.json()
    assert item["id"] == old_id
    assert item["title"] == "Old capsule"
    assert item["is_throwback"] is True
    assert "content" not in item  # Avoid returning more data than the card needs.

    second = http.get(f"/api/v1/memories/time-capsule?exclude_id={old_id}")
    assert second.status_code == 200
    assert second.json()["id"] == recent_id
    assert second.json()["is_throwback"] is False

    with project_scope(records["project"]), connect() as conn:
        count = conn.execute(
            "SELECT access_count FROM memories WHERE id=%s", (old_id,)
        ).fetchone()["access_count"]
        assert count == 0  # Resurfacing must not mark a memory accessed.
        conn.execute("UPDATE memories SET deleted_at=now() WHERE id=%s", (recent_id,))
        conn.commit()

    repeat = http.get(f"/api/v1/memories/time-capsule?exclude_id={old_id}")
    assert repeat.status_code == 200
    assert repeat.json()["id"] == old_id  # Only eligible memory left.

    assert http.get("/api/v1/memories/time-capsule?exclude_id=invalid").status_code == 422
    principal.scopes.remove("memory:read")
    assert http.get("/api/v1/memories/time-capsule").status_code == 403
    principal.scopes.add("memory:read")

    with project_scope(records["project"]), connect() as conn:
        conn.execute("UPDATE memories SET deleted_at=now() WHERE id=%s", (old_id,))
        conn.commit()
    empty = http.get("/api/v1/memories/time-capsule")
    assert empty.status_code == 200
    assert empty.json() is None
