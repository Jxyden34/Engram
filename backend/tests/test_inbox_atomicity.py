"""Verify approval, rollback and stale evidence on the actual project-scoped database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import chatgpt_import, document_memory_import
from app.database import connect, project_scope


@pytest.fixture(params=[document_memory_import, chatgpt_import], ids=["document", "chat"])
def inbox(request, monkeypatch):
    module = request.param
    queued = []
    monkeypatch.setattr(module, "_queue_enrichment", lambda mid, actor: queued.append(mid))
    with connect() as conn:
        pid = str(conn.execute("INSERT INTO projects(slug,name) VALUES (%s,'Inbox') RETURNING id",
                               (uuid4().hex,)).fetchone()["id"])
    with project_scope(pid):
        with connect() as conn:
            doc = conn.execute("""INSERT INTO documents(filename,object_key,byte_size,sha256,uploaded_by)
                VALUES ('fixture.md',%s,10,'sample','test') RETURNING id""", (uuid4().hex,)).fetchone()["id"]
            vector = str([1] + [0] * 383)
            if module is document_memory_import:
                job = conn.execute("""INSERT INTO document_memory_jobs(document_id,requested_by)
                    VALUES (%s,'test') RETURNING id""", (doc,)).fetchone()["id"]
                candidate = conn.execute("""INSERT INTO document_candidate_memories(job_id,document_id,title,content,embedding)
                    VALUES (%s,%s,'Title','Review',%s::vector) RETURNING id""", (job,doc,vector)).fetchone()["id"]
            else:
                job = conn.execute("""INSERT INTO chat_import_jobs(source_document_id,requested_by)
                    VALUES (%s,'test') RETURNING id""", (doc,)).fetchone()["id"]
                chat = conn.execute("""INSERT INTO chat_import_conversations(import_job_id,title,source_hash)
                    VALUES (%s,'Test','sample') RETURNING id""", (job,)).fetchone()["id"]
                candidate = conn.execute("""INSERT INTO candidate_memories(import_job_id,import_conversation_id,title,content,embedding)
                    VALUES (%s,%s,'Title','Review',%s::vector) RETURNING id""", (job,chat,vector)).fetchone()["id"]
        try:
            yield module, pid, doc, str(candidate), queued
        finally:
            with connect() as conn:
                conn.execute("DELETE FROM chat_import_jobs WHERE source_document_id=%s", (doc,))
                conn.execute("DELETE FROM documents WHERE id=%s", (doc,))
                conn.execute("DELETE FROM memories WHERE project_id=%s", (pid,))
                conn.execute("DELETE FROM projects WHERE id=%s", (pid,))


def test_concurrent_approval_commits_one_memory(inbox):
    module, pid, doc, candidate, queued = inbox
    start = Barrier(2)

    def approve(actor):
        with project_scope(pid):
            start.wait(timeout=10)
            try:
                module.accept_candidate(candidate, actor)
                return 200
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve, ["one", "two"])) == [200, 409]
    with connect() as conn:
        [row] = conn.execute("SELECT id,metadata FROM memories").fetchall()
        assert queued == [str(row["id"])]
        assert row["metadata"]["source_document_id"] == str(doc)
    with pytest.raises(HTTPException):
        module.reject_candidate(candidate, "late")


def test_approval_rolls_back_after_insert(inbox, monkeypatch):
    module, _, _, candidate, queued = inbox
    insert = module.insert_memory

    def interrupt(*args):
        insert(*args)
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(module, "insert_memory", interrupt)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            module.accept_candidate(candidate, "test")
    with connect() as conn:
        assert not conn.execute("SELECT id FROM memories").fetchall()
    assert not queued
    assert module.accept_candidate(candidate, "retry")["id"]


def test_other_project_and_deleted_source_cannot_be_approved(inbox):
    module, _, doc, candidate, queued = inbox
    with project_scope(str(uuid4())), pytest.raises(HTTPException) as denied:
        module.accept_candidate(candidate, "wrong-project")
    assert denied.value.status_code == 404
    with connect() as conn:
        conn.execute("UPDATE documents SET deleted_at=now() WHERE id=%s", (doc,))
    assert module.list_candidates() == []
    with pytest.raises(HTTPException) as deleted:
        module.accept_candidate(candidate, "test")
    assert deleted.value.status_code == 404
    assert not queued
