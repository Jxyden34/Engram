from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.database import connect, project_scope
from app.main import app
from app.security import hash_password, generate_api_key, bearer_principal
from app import oauth


def test_membership_consent_scope_and_revocation():
    slug = "team-" + uuid4().hex
    password = uuid4().hex
    admin, member = slug+"-site", slug+"-user"
    client_id = "mb_client_" + uuid4().hex
    with connect() as conn:
        project = str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'Team') RETURNING id", (slug,)).fetchone()["id"])
        for username in [admin, member]:
            uid = str(conn.execute("INSERT INTO users(username,password_hash,is_admin) VALUES (%s,%s,%s) RETURNING id",
                                   (username, hash_password(password), username == admin)).fetchone()["id"])
        conn.execute("""INSERT INTO oauth_clients(client_id,client_name,registration_type,redirect_uris,
                        allowed_scopes,created_by) VALUES (%s,'CI','static',%s,%s,'ci')""",
                     (client_id, ["http://localhost/callback"], sorted(oauth.OAUTH_SCOPES)))
    try:
        site, user = [TestClient(app, base_url="http://localhost", client=(f"192.0.2.{i}", 50000)) for i in (41,42)]
        for account, name in [(site, admin), (user, member)]:
            assert account.post("/api/v1/auth/login", json={"username": name, "password": password}).status_code == 200
            account.headers.update({"X-CSRF-Token": account.cookies["memory_csrf"], "X-Engram-Project": project})
        path = "/api/v1/project/members"
        read = "/api/v1/agent/runs"
        invite = "/api/v1/invitations"
        accept = invite + "?project_id=" + project
        assert user.get("/api/v1/projects").json() == []
        assert user.get(read).status_code == 404
        assert user.post(accept).status_code == 404
        assert site.put(path, json={"username": member, "role": "editor"}).json()["pending"]
        assert user.get(read).status_code == 404
        assert user.get(invite).json()[0]["id"] == project
        assert user.post(accept).status_code == 200
        assert user.post(accept).status_code == 404
        assert user.get(read).status_code == 200
        assert user.get("/api/v1/projects").json()[0]["role"] == "editor"
        assert user.put(path, json={"username": member, "role": "owner"}).status_code == 403
        assert user.get(read, headers={"X-Engram-Project": str(uuid4())}).status_code == 404
        key, prefix, digest = generate_api_key()
        with project_scope(project), connect() as conn:
            conn.execute("""INSERT INTO api_keys(owner_id,name,key_prefix,key_hash,scopes)
                VALUES (%s,'team',%s,%s,%s)""", (uid, prefix, digest, ["memory:write","keys:admin"]))
        credential = {"Authorization": "Bearer " + key, "X-Engram-Project": project}
        api = TestClient(app, base_url="http://localhost")
        assert api.get("/api/v1/auth/me", headers=credential).json()["scopes"] == ["memory:write"]
        grant = (client_id, uid, "http://localhost/callback", ["mcp:use","memory:read","memory:write"],
                 oauth.mcp_resource(), oauth._pkce_s256("v" * 43))
        with project_scope(project):
            code = oauth.create_authorization_code(*grant)
        tokens = oauth.exchange_authorization_code({"client_id": client_id, "code": code,
            "redirect_uri": grant[2], "code_verifier": "v" * 43, "resource": grant[4]})
        import json
        tokens = json.loads(tokens.body)
        assert "memory:write" in bearer_principal(tokens["access_token"], grant[4]).scopes
        assert site.put(path, json={"username": member, "role": "viewer"}).status_code == 200
        assert api.get("/api/v1/auth/me", headers=credential).status_code == 401
        assert bearer_principal(tokens["access_token"], grant[4]) is None
        assert oauth.exchange_refresh_token({"client_id": client_id, "refresh_token": tokens["refresh_token"],
                                             "resource": grant[4]}).status_code == 400
        with project_scope(project), pytest.raises(HTTPException) as denied:
            oauth.create_authorization_code(*grant)
        assert denied.value.status_code == 403
        assert user.get(read).status_code == 200
        assert user.post("/api/v1/memories", json={"title": "Denied", "content": "Viewer write"}).status_code == 403
        assert site.delete(path, params={"username": member}).status_code == 200
        assert user.get(read).status_code == 404
        assert user.get("/api/v1/projects").json() == []
        with connect() as conn:
            assert not conn.execute("SELECT * FROM project_memberships WHERE user_id=%s", (uid,)).fetchall()
        with project_scope(project), connect() as conn:
            assert conn.execute("SELECT count(*) AS n FROM audit_log WHERE entity_type='project_member'").fetchone()["n"] == 4
    finally:
        with project_scope(project), connect() as conn:
            conn.execute("DELETE FROM audit_log WHERE project_id=%s", (project,))
            conn.execute("DELETE FROM api_keys WHERE project_id=%s", (project,))
            conn.execute("DELETE FROM oauth_clients WHERE client_id=%s", (client_id,))
            conn.execute("DELETE FROM users WHERE username IN (%s,%s)", (admin, member))
            conn.execute("DELETE FROM projects WHERE id=%s", (project,))
        with connect() as conn:
            conn.execute("DELETE FROM audit_log WHERE actor IN (%s,%s)", ("user:"+admin, "user:"+member))
