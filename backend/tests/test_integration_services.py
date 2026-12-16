from uuid import uuid4
import json
from unittest.mock import patch

from redis import Redis
from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.config import settings
from app.database import connect, project_scope
from app.memory_agent import (
    scan, list_proposals, list_runs, get_schedule, set_schedule, queue_due_scans, run_scan,
    draft_consolidation,
)
from app import oauth
from app.projects import resolve_project, search_across
from app.security import Principal


def test_mobile_login_project_scope_and_revocation():
    from app.main import app
    from app.security import hash_password

    username = f"mobile-{uuid4().hex[:12]}"
    password = f"beta-{uuid4().hex}"
    slug = f"mobile-{uuid4().hex[:12]}"
    key_id = None
    with connect() as conn:
        user_id = conn.execute(
            "INSERT INTO users(username,password_hash,is_admin) VALUES (%s,%s,true) RETURNING id",
            (username, hash_password(password)),
        ).fetchone()["id"]
        project_id = str(conn.execute(
            "INSERT INTO projects(slug,name,created_by) VALUES (%s,'Mobile beta',%s) RETURNING id",
            (slug, user_id),
        ).fetchone()["id"])
        conn.commit()

    try:
        client = TestClient(app)
        login_response = client.post("/api/v1/mobile/login", json={"username": username, "password": password})
        assert login_response.status_code == 200
        assert login_response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in login_response.headers
        token = login_response.json()["token"]
        assert token.startswith("mb_mobile_")
        headers = {"Authorization": f"Bearer {token}", "X-Engram-Project": project_id}
        projects_response = client.get("/api/v1/projects", headers=headers)
        assert projects_response.status_code == 200
        assert project_id in {str(project["id"]) for project in projects_response.json()}
        memory_response = client.get("/api/v1/memories", headers=headers)
        assert memory_response.status_code == 200
        with project_scope(project_id):
            with connect() as conn:
                first = str(conn.execute("INSERT INTO memories(title,content,embedding,created_by,updated_by) VALUES ('Mobile decision','We decided to launch on Friday after review.',%s::vector,'test','test') RETURNING id", ('[' + ','.join(['0'] * 384) + ']',)).fetchone()['id'])
                second = str(conn.execute("INSERT INTO memories(title,content,created_by,updated_by) VALUES ('Mobile context','Connected context','test','test') RETURNING id").fetchone()['id'])
                conn.execute("INSERT INTO memory_versions(memory_id,version_no,snapshot,actor,reason) VALUES (%s,1,%s::jsonb,'test','Previous decision')", (first, json.dumps({'title': 'Mobile decision', 'content': 'Earlier decision text'})))
                conn.execute("INSERT INTO memory_relations(from_memory_id,to_memory_id,relation_type,created_by) VALUES (%s,%s,'supports','test')", (first, second))
                conn.commit()
        versions_response = client.get(f'/api/v1/memories/{first}/versions', headers=headers)
        assert versions_response.json()[0]['snapshot']['content'] == 'Earlier decision text'
        assert client.get(f'/api/v1/memories/{first}/relations', headers=headers).json()[0]['to_memory_id'] == second
        with patch('app.intelligence.embed_literal', return_value='[' + ','.join(['0'] * 384) + ']'), patch('app.ask._ollama_json', return_value={'claims': [], 'insufficient': True}):
            answer_response = client.post('/api/v1/ask', headers=headers, json={'question': 'When is launch?'})
        assert answer_response.status_code == 200
        assert answer_response.json()['project_id'] == project_id
        assert [source['id'] for source in answer_response.json()['sources']] == [first]
        personal_headers = {**headers, 'X-Engram-Project': '00000000-0000-0000-0000-000000000001'}
        for suffix in ['', '/versions', '/relations']:
            assert client.get(f'/api/v1/memories/{first}{suffix}', headers=personal_headers).status_code == 404
        key_response = client.post('/api/v1/keys', headers=headers, json={
            'name': slug, 'scopes': ['memory:read', 'document:read', 'mcp:use'],
        })
        assert key_response.status_code == 201
        key_id = key_response.json()['id']
        key_headers = {'Authorization': f"Bearer {key_response.json()['token']}"}
        assert client.get(f'/api/v1/memories/{first}', headers=key_headers).status_code == 200
        wrong_project = {**key_headers, 'X-Engram-Project': personal_headers['X-Engram-Project']}
        assert client.get('/api/v1/memories', headers=wrong_project).status_code == 403
        assert client.post('/mcp', headers=wrong_project, json={}).status_code == 403
        with TestClient(app, base_url='http://localhost') as mcp_client:
            mcp_response = mcp_client.post('/mcp', headers={
                **key_headers, 'Accept': 'application/json, text/event-stream',
            }, json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                     'params': {'name': 'memory_get', 'arguments': {'memory_id': first}}})
            assert mcp_response.status_code == 200
            assert not mcp_response.json()['result'].get('isError', False)
            assert first in json.dumps(mcp_response.json()['result'])
        assert client.post("/api/v1/mobile/logout", headers=headers).status_code == 200
        assert client.get("/api/v1/memories", headers=headers).status_code == 401
    finally:
        if key_id:
            with connect() as conn:
                conn.execute('DELETE FROM api_keys WHERE id=%s', (key_id,))
                conn.commit()
        with project_scope(project_id):
            with connect() as conn:
                conn.execute('DELETE FROM memory_relations WHERE project_id=%s', (project_id,))
                conn.execute('DELETE FROM memory_versions WHERE project_id=%s', (project_id,))
                conn.execute('DELETE FROM memories WHERE project_id=%s', (project_id,))
                conn.commit()
        with connect() as conn:
            conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
            conn.execute("DELETE FROM users WHERE id=%s", (user_id,))
            conn.execute("DELETE FROM audit_log WHERE actor=%s", (f"user:{username}",))
            conn.commit()


def test_postgres_connectivity_and_schema():
    with connect() as conn:
        row = conn.execute("SELECT 1 AS value").fetchone()
        assert row["value"] == 1

        vector = conn.execute(
            """
            SELECT extname
            FROM pg_extension
            WHERE extname = 'vector'
            """
        ).fetchone()

        assert vector is not None
        assert vector["extname"] == "vector"

        rows = conn.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            """
        ).fetchall()

        tables = {row["table_name"] for row in rows}

        assert "memories" in tables
        assert "documents" in tables


def test_alpha_review_filters_isolation_stale_sources_and_retry():
    from app.memory_agent import approve
    from app import memories
    slug = f'alpha-{uuid4().hex[:12]}'
    with connect() as conn:
        project = str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'Alpha test') RETURNING id", (slug,)).fetchone()['id'])
        conn.commit()
    vector = '[' + ','.join(['1'] + ['0'] * 383) + ']'
    other_vector = '[' + ','.join(['0.8','0.6'] + ['0'] * 382) + ']'
    try:
        with project_scope(project):
            with connect() as conn:
                a = conn.execute("INSERT INTO memories(title,content,memory_type,embedding,updated_at,created_by,updated_by) VALUES ('Decision','Launch after human review','decision',%s::vector,'2026-09-30T23:59:59Z','test','test') RETURNING id,updated_at", (vector,)).fetchone()
                b = conn.execute("INSERT INTO memories(title,content,embedding,updated_at,created_by,updated_by) VALUES ('Context','Launch context',%s::vector,'2026-10-01T00:00:00Z','test','test') RETURNING id,updated_at", (other_vector,)).fetchone()
                conn.commit()
            with patch.object(memories, 'embed_literal', return_value=vector):
                assert [str(row['id']) for row in memories.search('Launch', 5, 'decision', since='2026-09-30', until='2026-09-30')] == [str(a['id'])]
                assert memories.search('Launch', 5, None, since='2026-10-02') == []
            assert scan()['created']['related'] == 1
            proposal = next(item for item in list_proposals() if item['proposal_type'] == 'related')
            expected = {a['id']: a['updated_at'], b['id']: b['updated_at']}
        with pytest.raises(HTTPException) as error:
            approve(str(proposal['id']), 'test', {'source_updated_at': expected})
        assert error.value.status_code == 404
        with project_scope(project):
            wrong = {a['id']: b['updated_at'], b['id']: b['updated_at']}
            with pytest.raises(HTTPException) as error:
                approve(str(proposal['id']), 'test', {'source_updated_at': wrong})
            assert error.value.status_code == 409
            assert memories.relations(str(a['id'])) == []
            with connect() as conn:
                a['updated_at'] = conn.execute("UPDATE memories SET updated_at=updated_at + interval '1 second' WHERE id=%s RETURNING updated_at", (a['id'],)).fetchone()['updated_at']
                conn.commit()
            expected[a['id']] = a['updated_at']
            with pytest.raises(HTTPException) as error:
                approve(str(proposal['id']), 'test', {'source_updated_at': expected})
            assert error.value.status_code == 409, 'A current client snapshot cannot approve an obsolete suggestion'
            assert scan()['created']['related'] == 1
            approved = approve(str(proposal['id']), 'test', {'source_updated_at': expected})
            assert approved['status'] == 'accepted'
            assert approve(str(proposal['id']), 'test', {'source_updated_at': expected})['id'] == approved['id']
            assert len(memories.relations(str(a['id']))) == 1
            assert scan()['created']['related'] == 0
            with connect() as conn:
                ids = [str(proposal['memory_id']), str(proposal['related_memory_id'])]
                stamps = {str(a['id']): a['updated_at'], str(b['id']): b['updated_at']}
                source_contents = {str(a['id']): 'Launch after human review', str(b['id']): 'Launch context'}
                evidence = {'draft': {'safe_to_merge': True, 'title':'Draft','content':'Draft content',
                    'quotes':[{'source':i+1,'quote':source_contents[key]} for i,key in enumerate(ids)],
                    'source_updated_at':[stamps[id].isoformat() for id in ids]}}
                duplicate = str(conn.execute("INSERT INTO agent_proposals(proposal_type,memory_id,related_memory_id,reason,evidence) VALUES ('duplicate',%s,%s,'Review',%s::jsonb) RETURNING id", (*ids, json.dumps(evidence))).fetchone()['id'])
                conn.commit()
            with patch.object(memories, 'embed_literal', return_value=vector), patch.object(memories, '_queue_enrichment'):
                payload = {'source_updated_at': expected, 'title':'Human edited title', 'content':'Human reviewed combined content'}
                result = approve(duplicate, 'human-reviewer', payload)
                assert approve(duplicate, 'human-reviewer', payload)['result_memory_id'] == result['result_memory_id']
            saved = memories.get(str(result['result_memory_id']))
            assert saved['title'] == payload['title']
            assert saved['content'] == payload['content']
            assert len(saved['metadata']['supporting_quotes']) == 2
            assert {str(r['to_memory_id']) for r in memories.relations(str(result['result_memory_id']))} == set(ids)
            assert memories.get(str(a['id']))['content'] == 'Launch after human review'
            assert memories.get(str(b['id']))['content'] == 'Launch context'
            assert len(list_proposals('accepted')) == 2
    finally:
        with project_scope(project):
            with connect() as conn:
                conn.execute('DELETE FROM agent_proposals WHERE project_id=%s', (project,))
                conn.execute('DELETE FROM memory_relations WHERE project_id=%s', (project,))
                conn.execute('DELETE FROM memories WHERE project_id=%s', (project,))
                conn.commit()
        with connect() as conn:
            conn.execute('DELETE FROM projects WHERE id=%s', (project,))
            conn.commit()


def test_redis_round_trip():
    client = Redis.from_url(
        settings().redis_url,
        decode_responses=True,
    )

    key = f"engram:ci:{uuid4()}"

    try:
        assert client.ping() is True
        assert client.set(key, "integration-ok", ex=30) is True
        assert client.get(key) == "integration-ok"
    finally:
        client.delete(key)


def test_project_rls_and_agent_proposals():
    slug = f"ci-{uuid4().hex[:12]}"
    with connect() as conn:
        assert conn.execute("SELECT current_user AS role").fetchone()["role"] == "engram_runtime"
        project_id = str(conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'CI project') RETURNING id", (slug,)
        ).fetchone()["id"])
        entity_id = str(conn.execute(
            "INSERT INTO entities(name,normalized_name,created_by,updated_by) VALUES (%s,%s,'test','test') RETURNING id",
            (slug, slug),
        ).fetchone()["id"])
        conn.commit()
    key = Principal("test", None, None, False, {"memory:read"}, "api_key", project_id)
    assert resolve_project(key, None) == project_id
    with pytest.raises(HTTPException) as exc:
        resolve_project(key, "00000000-0000-0000-0000-000000000001")
    assert exc.value.status_code == 403
    with project_scope(project_id):
        with connect() as conn:
            project_entity_id = str(conn.execute(
                "INSERT INTO entities(name,normalized_name,created_by,updated_by) VALUES (%s,%s,'test','test') RETURNING id",
                (slug, slug),
            ).fetchone()["id"])
            memory_id = str(conn.execute("""
                INSERT INTO memories(title, content, source_type, confidence, created_by, updated_by)
                VALUES ('CI source', 'Project-only content', 'document_import', 0.4, 'test', 'test')
                RETURNING id
            """).fetchone()["id"])
            conn.commit()
        created = scan()["created"]
        assert created["missing_provenance"] == 1
        assert created["low_confidence"] == 1
        assert any(str(p["memory_id"]) == memory_id for p in list_proposals())
    with connect() as conn:
        assert conn.execute("SELECT id FROM memories WHERE id=%s", (memory_id,)).fetchone() is None
        assert conn.execute("SELECT id FROM agent_proposals WHERE memory_id=%s", (memory_id,)).fetchone() is None
    with project_scope(project_id):
        with connect() as conn:
            conn.execute("DELETE FROM agent_proposals WHERE memory_id=%s", (memory_id,))
            conn.execute("DELETE FROM memories WHERE id=%s", (memory_id,))
            conn.execute("DELETE FROM entities WHERE id=%s", (project_entity_id,))
            conn.commit()
    with connect() as conn:
        conn.execute("DELETE FROM entities WHERE id=%s", (entity_id,))
        conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
        conn.commit()


def test_oauth_tokens_stay_in_consented_project():
    slug = f"oauth-{uuid4().hex[:12]}"
    client_id = f"mb_client_{uuid4().hex}"
    with connect() as conn:
        project_id = str(conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'OAuth CI') RETURNING id", (slug,)
        ).fetchone()["id"])
        user_id = str(conn.execute(
            "INSERT INTO users(username,password_hash) VALUES (%s,'ci') RETURNING id", (slug,)
        ).fetchone()["id"])
        conn.execute("""
            INSERT INTO oauth_clients(client_id,client_name,registration_type,redirect_uris,
                                      allowed_scopes,created_by)
            VALUES (%s,'CI client','static',%s,%s,'ci')
        """, (client_id, ["http://localhost/callback"], ["mcp:use", "memory:read"]))
        conn.commit()
    with project_scope(project_id), connect() as conn:
        conn.execute("INSERT INTO project_memberships(user_id,role,accepted_at) VALUES (%s,'editor',now())", (user_id,))
    verifier = "v" * 43
    with project_scope(project_id):
        code = oauth.create_authorization_code(
            client_id, user_id, "http://localhost/callback",
            ["mcp:use", "memory:read"], oauth.mcp_resource(), oauth._pkce_s256(verifier),
        )
    response = oauth.exchange_authorization_code({
        "code": code, "client_id": client_id, "redirect_uri": "http://localhost/callback",
        "code_verifier": verifier, "resource": oauth.mcp_resource(),
    })
    tokens = json.loads(response.body)
    principal = oauth.oauth_access_token_principal(tokens["access_token"], oauth.mcp_resource())
    assert principal.project_id == project_id
    assert resolve_project(principal, project_id) == project_id
    with pytest.raises(HTTPException) as exc:
        resolve_project(principal, "00000000-0000-0000-0000-000000000001")
    assert exc.value.status_code == 403
    renewed = oauth.exchange_refresh_token({
        "refresh_token": tokens["refresh_token"], "client_id": client_id,
        "resource": oauth.mcp_resource(),
    })
    renewed_tokens = json.loads(renewed.body)
    assert oauth.oauth_access_token_principal(
        renewed_tokens["access_token"], oauth.mcp_resource()
    ).project_id == project_id
    with connect() as conn:
        rows = conn.execute("""
            SELECT DISTINCT project_id FROM oauth_access_tokens WHERE client_id=%s
        """, (client_id,)).fetchall()
        assert [str(row["project_id"]) for row in rows] == [project_id]
        conn.execute("DELETE FROM oauth_access_tokens WHERE client_id=%s", (client_id,))
        conn.execute("DELETE FROM oauth_refresh_tokens WHERE client_id=%s", (client_id,))
        conn.execute("DELETE FROM oauth_authorization_codes WHERE client_id=%s", (client_id,))
        conn.execute("DELETE FROM oauth_consents WHERE client_id=%s", (client_id,))
        conn.execute("DELETE FROM oauth_clients WHERE client_id=%s", (client_id,))
        conn.execute("DELETE FROM users WHERE id=%s", (user_id,))
        conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
        conn.commit()


def test_agent_schedule_queues_and_records_project_scan():
    slug = f"agent-{uuid4().hex[:12]}"
    with connect() as conn:
        project_id = str(conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'Agent CI') RETURNING id", (slug,)
        ).fetchone()["id"])
        conn.commit()
    with project_scope(project_id):
        with connect() as conn:
            memory_id = str(conn.execute("""
                INSERT INTO memories(title,content,source_type,created_by,updated_by)
                VALUES ('Agent CI','Check provenance','document_import','ci','ci') RETURNING id
            """).fetchone()["id"])
            conn.commit()
        assert set_schedule(True, 24)["enabled"] is True
        with connect() as conn:
            conn.execute("""
                UPDATE agent_scan_schedules SET next_scan_at=now() - interval '1 minute'
                WHERE project_id=%s
            """, (project_id,))
            conn.commit()
    with patch("app.connectors.queue") as mock_queue:
        assert queue_due_scans() == 1
        mock_queue.return_value.enqueue.assert_called_once()
        assert mock_queue.return_value.enqueue.call_args.kwargs["meta"] == {"project_id": project_id}
    with project_scope(project_id):
        runs = list_runs()
        assert len(runs) == 1 and runs[0]["status"] == "queued"
        with connect() as conn:
            conn.execute("UPDATE agent_scan_schedules SET next_scan_at=now()-interval '1 minute'")
        with patch("app.connectors.queue") as queued:
            assert queue_due_scans() == 0
            queued.assert_not_called()
        with patch("app.memory_agent._ollama_json", side_effect=TimeoutError):
            result = run_scan(str(runs[0]["id"]))
        assert result["created"]["missing_provenance"] == 1
        assert result["model_calls"] == 0 and result["observed"] == 1
        assert run_scan(str(runs[0]["id"])) == result
        assert list_runs()[0]["status"] == "completed"
        assert get_schedule()["next_scan_at"] is not None
        with patch("app.connectors.queue", side_effect=ConnectionError("private queue detail")):
            assert queue_due_scans() == 0
        assert list_runs()[0]["status"] == "failed"
        assert "private queue detail" not in list_runs()[0]["error_message"]
        with connect() as conn:
            conn.execute("""
                INSERT INTO memories(title,content,source_type,created_by,updated_by)
                SELECT 'Agent CI','Check provenance','document_import','ci','ci'
                FROM generate_series(1,104)
            """)
        from app.memory_agent import create_run
        batches = [run_scan(str(create_run("scheduled")["id"])) for _ in range(2)]
        assert [batch["observed"] for batch in batches] == [100, 5]
        assert sum(batch["total"] for batch in batches) == 104
        set_schedule(False, 24)
        assert run_scan(str(create_run("scheduled")["id"]))["skipped"] == "Schedule disabled"
    assert all(str(run["id"]) != str(runs[0]["id"]) for run in list_runs())
    with project_scope(project_id):
        with connect() as conn:
            conn.execute("DELETE FROM memories WHERE project_id=%s", (project_id,))
            conn.execute("DELETE FROM agent_scan_runs WHERE project_id=%s", (project_id,))
            conn.execute("DELETE FROM agent_scan_schedules WHERE project_id=%s", (project_id,))
            conn.execute("DELETE FROM memories WHERE id=%s", (memory_id,))
            conn.commit()
    with connect() as conn:
        conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
        conn.commit()


def test_cross_project_search_requires_admin_and_preserves_boundaries():
    vector = "[" + ",".join(["1"] + ["0"] * 383) + "]"
    ids = []
    for name in ("alpha", "beta"):
        slug = f"search-{name}-{uuid4().hex[:8]}"
        with connect() as conn:
            project_id = str(conn.execute(
                "INSERT INTO projects(slug,name) VALUES (%s,%s) RETURNING id", (slug, name)
            ).fetchone()["id"])
            conn.commit()
        ids.append(project_id)
        with project_scope(project_id):
            with connect() as conn:
                conn.execute("""
                    INSERT INTO memories(title,content,embedding,created_by,updated_by)
                    VALUES (%s,'Project-specific fact',%s::vector,'ci','ci')
                """, (name, vector))
                conn.commit()
    key = Principal("ci", None, None, False, {"memory:read"}, "api_key", ids[0])
    with pytest.raises(HTTPException) as exc:
        search_across(key, ids, "fact", 10, None, False)
    assert exc.value.status_code == 403
    admin = Principal("ci", None, None, True, {"memory:read"}, "session")
    with patch("app.projects.embed_literal", return_value=vector):
        both = search_across(admin, ids, "fact", 10, None, False)
        single = search_across(admin, [ids[0]], "fact", 10, None, False)
    assert {item["project_id"] for item in both} == set(ids)
    assert len(single) == 1 and single[0]["project_id"] == ids[0]
    with connect() as conn:
        assert conn.execute("SELECT id FROM memories WHERE id=%s", (both[0]["id"],)).fetchone() is None
    for project_id in ids:
        with project_scope(project_id):
            with connect() as conn:
                conn.execute("DELETE FROM memories")
                conn.commit()
        with connect() as conn:
            conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
            conn.commit()


def test_agent_draft_is_review_only_and_project_scoped():
    slug = f"draft-{uuid4().hex[:12]}"
    with connect() as conn:
        project_id = str(conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'Draft CI') RETURNING id", (slug,)
        ).fetchone()["id"])
        conn.commit()
    with project_scope(project_id):
        with connect() as conn:
            first = conn.execute("""
                INSERT INTO memories(title,content,created_by,updated_by)
                VALUES ('First','Original fact A','ci','ci') RETURNING id
            """).fetchone()["id"]
            second = conn.execute("""
                INSERT INTO memories(title,content,created_by,updated_by)
                VALUES ('Second','Original fact B','ci','ci') RETURNING id
            """).fetchone()["id"]
            proposal_id = str(conn.execute("""
                INSERT INTO agent_proposals(proposal_type,memory_id,related_memory_id,reason)
                VALUES ('duplicate',%s,%s,'CI pair') RETURNING id
            """, (first, second)).fetchone()["id"])
            conn.commit()
    with pytest.raises(HTTPException) as exc:
        draft_consolidation(proposal_id)
    assert exc.value.status_code == 404
    with project_scope(project_id):
        before = list_proposals()[0]
        with patch("app.memory_agent._ollama_json", side_effect=TimeoutError("private provider details")):
            with pytest.raises(HTTPException) as unavailable:
                draft_consolidation(proposal_id)
        assert unavailable.value.status_code == 503
        assert "private" not in unavailable.value.detail
        assert list_proposals()[0] == before
        with patch('app.memory_agent._ollama_json', return_value={
            'safe_to_merge': True, 'title':'Bad draft', 'content':'Invented summary', 'reason':'Test',
            'quotes':[{'source':1,'quote':'Original fact A'},{'source':2,'quote':'Invented source text'}],
        }):
            with pytest.raises(HTTPException) as bad_quote:
                draft_consolidation(proposal_id)
            assert bad_quote.value.status_code == 502
        with patch("app.memory_agent._ollama_json", return_value={
            "safe_to_merge": True, "title": "Combined", "content": "A and B", "reason": "Same topic",
            "quotes": [{"source":1,"quote":"Original fact A"},{"source":2,"quote":"Original fact B"}],
        }):
            draft = draft_consolidation(proposal_id)
        assert draft["title"] == "Combined"
        assert list_proposals()[0]["evidence"]["draft"]["content"] == "A and B"
        assert list_proposals()[0]["draft_stale"] is False
        with connect() as conn:
            contents = [row["content"] for row in conn.execute(
                "SELECT content FROM memories WHERE id=ANY(%s::uuid[]) ORDER BY title",
                ([str(first), str(second)],),
            )]
            assert contents == ["Original fact A", "Original fact B"]
            conn.execute("UPDATE memories SET updated_at=now() + interval '1 second' WHERE id=%s", (first,))
            conn.commit()
        assert list_proposals()[0]["draft_stale"] is True
        with connect() as conn:
            conn.execute("DELETE FROM agent_proposals WHERE id=%s", (proposal_id,))
            conn.execute("DELETE FROM memories WHERE id=ANY(%s::uuid[])", ([str(first), str(second)],))
            conn.commit()
    with connect() as conn:
        conn.execute("DELETE FROM projects WHERE id=%s", (project_id,))
        conn.commit()
