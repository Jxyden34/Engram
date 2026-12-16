from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import psycopg
import pytest
from fastapi import HTTPException

from app.database import connect, project_scope
from app.security import Principal
from app import project_usage as usage


def test_limits_and_content_free_activation():
    name = "usage-" + uuid4().hex
    with connect() as conn:
        project = str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'usage') RETURNING id",(name,)).fetchone()["id"])
        uid = str(conn.execute("INSERT INTO users(username,password_hash,is_admin) VALUES (%s,'test',true) RETURNING id",(name,)).fetchone()["id"])
    admin = Principal("test",uid,name,True,set(),"session")
    token = Principal("test",uid,name,False,{"memory:read"},"api_key",project)
    def add(owner):
        with project_scope(project), connect() as conn:
            return str(conn.execute("""INSERT INTO memories(owner_id,title,content,created_by,updated_by)
                    VALUES (%s,'Private','Private','test','test') RETURNING id""",(owner,)).fetchone()["id"])
    with project_scope(project):
        try:
            limits = usage.Limits(memory_limit=3,user_limit=2)
            with pytest.raises(HTTPException):
                usage.configure(token,limits)
            with pytest.raises(HTTPException):
                usage.consent(token,True)
            old = add(uid)
            usage.retrieved(admin,[old])
            assert not usage.status(admin)["consent"]
            usage.configure(admin,limits)
            usage.consent(admin,True)
            usage.retrieved(admin,[old])
            assert not usage.status(admin)["activated"]
            recent = add(uid)
            usage.retrieved(token,[recent])
            assert not usage.status(admin)["activated"]
            usage.retrieved(admin,[recent])
            assert usage.status(admin)["activated"]
            with pytest.raises(psycopg.Error) as quota:
                add(uid)
            assert quota.value.sqlstate == "P3702"
            with ThreadPoolExecutor(max_workers=2) as pool:
                attempts = [pool.submit(add,None) for _ in range(2)]
                errors = [f.exception() for f in attempts if f.exception()]
                assert len(errors)==1 and errors[0].sqlstate=="P3702"
            assert usage.status(admin)["memories"] == 3
            with project_scope(str(uuid4())):
                other = usage.status(admin)
                assert not other["consent"] and not other["memory_limit"] and not other["memories"]
            usage.consent(admin,False)
            with connect() as conn:
                assert not conn.execute("SELECT * FROM activation_consent").fetchall()
        finally:
            with connect() as conn:
                conn.execute("DELETE FROM audit_log WHERE project_id=%s",(project,))
                conn.execute("DELETE FROM memories WHERE project_id=%s",(project,))
                conn.execute("DELETE FROM projects WHERE id=%s",(project,))
                conn.execute("DELETE FROM users WHERE id=%s",(uid,))
