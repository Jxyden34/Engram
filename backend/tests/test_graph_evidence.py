from contextlib import nullcontext
from time import monotonic
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import knowledge
from app.database import connect


def test_graph_pages_hub_evidence_and_project_boundary(monkeypatch):
    with connect() as conn:
        monkeypatch.setattr(knowledge, "connect", lambda: nullcontext(conn))
        project_id = conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'Graph') RETURNING id",
            (f"graph-{uuid4().hex}",),
        ).fetchone()["id"]
        conn.execute("SELECT set_config('engram.project_id', %s, true)", (str(project_id),))
        conn.execute("SET LOCAL statement_timeout='5s'")
        entities = conn.execute("""
            INSERT INTO entities(name,normalized_name,created_by,updated_by)
            SELECT 'Node ' || i,'node ' || i,'test','test' FROM generate_series(1,2000) i
            RETURNING id
        """).fetchall()
        hub = entities[0]["id"]
        memory = conn.execute("""
            INSERT INTO memories(title,content,created_by,updated_by)
            VALUES ('Source','Evidence','test','test') RETURNING id
        """).fetchone()["id"]
        conn.execute("""
            INSERT INTO entity_relations(from_entity_id,to_entity_id,relation_type,source_memory_id,created_by)
            SELECT %s,id,'uses',%s,'test' FROM entities WHERE id<>%s
        """, (hub, memory, hub))
        conn.execute("INSERT INTO memory_entity_links(memory_id,entity_id) VALUES (%s,%s)", (memory, hub))
        conn.execute("""
            INSERT INTO memory_versions(memory_id, version_no, snapshot, actor)
            VALUES (%s,1,'{}','test')
        """, (memory,))
        conn.execute("""
            WITH doc AS (
              INSERT INTO documents(filename,object_key,byte_size,sha256,uploaded_by)
              VALUES ('a.md',%s,1,'abc','test') RETURNING id
            ), job AS (
              INSERT INTO document_memory_jobs(document_id,requested_by)
              SELECT id,'test' FROM doc RETURNING id,document_id
            )
            INSERT INTO document_candidate_memories(job_id,document_id,title,content,comparison,nearest_memory_id)
            SELECT id,document_id,'Check','Conflict','conflicts',%s FROM job
        """, (uuid4().hex, memory))
        start = monotonic()
        first = knowledge.graph(40)
        second = knowledge.graph(40, 40)
        detail = knowledge.get_entity(str(hub), limit=25)
        assert monotonic() - start < 5
        assert first["has_more"] and len(first["nodes"]) == 40
        assert first["nodes"][0]["relation_count"] == 1999
        assert {n["id"] for n in first["nodes"]}.isdisjoint(n["id"] for n in second["nodes"])
        assert len(first["edges"]) == 39
        assert detail["memories"][0]["versions"] == detail["memories"][0]["conflicts"] == 1
        assert detail["has_more"] and len(detail["relations"]) == 25
        assert all(r["source_memory_id"] == memory for r in detail["relations"])
        conn.execute("SELECT set_config('engram.project_id', %s, true)", (str(uuid4()),))
        assert knowledge.graph()["nodes"] == []
        with pytest.raises(HTTPException) as error:
            knowledge.get_entity(str(hub))
        assert error.value.status_code == 404
        conn.rollback()
