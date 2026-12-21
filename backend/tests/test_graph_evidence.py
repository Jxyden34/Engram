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
        conn.execute("UPDATE entities SET entity_type='topic' WHERE id=%s", (hub,))
        assert [n["id"] for n in knowledge.graph(entity_type="topic")["nodes"]] == [hub]
        user = conn.execute(
            "INSERT INTO users(username,display_name,password_hash) VALUES (%s,'Alex','test') RETURNING id",
            (f"graph-{uuid4().hex}",),
        ).fetchone()["id"]
        conn.execute("UPDATE memories SET owner_id=%s WHERE id=%s", (user, memory))
        personal = knowledge.graph(500, owner_id=str(user))
        assert len(personal["nodes"]) == 240
        assert personal["profile"]["display_name"] == "Alex"
        assert personal["profile"]["memories"] == personal["profile"]["entities"] == 1
        assert personal["nodes"][0]["my_memory_count"] == 1
        assert sum(n["my_memory_count"] for n in personal["nodes"]) == 1
        mine = knowledge.graph(owner_id=str(user), only_mine=True)
        assert [n["id"] for n in mine["nodes"]] == [hub]
        assert not mine["has_more"]
        start = monotonic()
        first = knowledge.graph(40)
        second = knowledge.graph(40, 40)
        detail = knowledge.get_entity(str(hub), limit=25)
        assert monotonic() - start < 5
        assert "profile" not in first and "my_memory_count" not in first["nodes"][0]
        assert first["has_more"] and len(first["nodes"]) == 40
        assert first["nodes"][0]["relation_count"] == 1999
        assert {n["id"] for n in first["nodes"]}.isdisjoint(n["id"] for n in second["nodes"])
        assert len(first["edges"]) == 39
        assert detail["memories"][0]["versions"] == detail["memories"][0]["conflicts"] == 1
        assert detail["has_more"] and len(detail["relations"]) == 25
        assert all(r["source_memory_id"] == memory for r in detail["relations"])
        second_project = conn.execute(
            "INSERT INTO projects(slug,name) VALUES (%s,'Other graph') RETURNING id",
            (f"graph-{uuid4().hex}",),
        ).fetchone()["id"]
        conn.execute("SELECT set_config('engram.project_id', %s, true)", (str(second_project),))
        assert knowledge.graph()["nodes"] == []
        assert knowledge.graph(owner_id=str(user))["profile"]["memories"] == 0
        other = conn.execute("""
            INSERT INTO entities(name,normalized_name,entity_type,created_by,updated_by)
            VALUES ('Node 1','node 1','topic','test','test') RETURNING id
        """).fetchone()["id"]
        assert [n["id"] for n in knowledge.graph(entity_type="topic")["nodes"]] == [other]
        assert knowledge.get_entity(str(other))["memories"] == []
        with pytest.raises(HTTPException) as error:
            knowledge.get_entity(str(hub))
        assert error.value.status_code == 404
        conn.rollback()


def test_memory_map_batches_include_unlinked_and_respect_visibility(monkeypatch):
    with connect() as conn:
        monkeypatch.setattr(knowledge, "connect", lambda: nullcontext(conn))

        def new_project():
            project = conn.execute(
                "INSERT INTO projects(slug,name) VALUES (%s,'Map') RETURNING id",
                (f"map-{uuid4().hex}",),
            ).fetchone()["id"]
            conn.execute("SELECT set_config('engram.project_id', %s, true)", (str(project),))

        new_project()
        user = conn.execute(
            "INSERT INTO users(username,display_name,password_hash) VALUES (%s,'Alex','test') RETURNING id",
            (f"map-{uuid4().hex}",),
        ).fetchone()["id"]
        conn.execute("""
            INSERT INTO memories(title, content, created_by, updated_by, owner_id)
            SELECT 'Memory ' || i, 'Evidence ' || i, 'test', 'test', %s
            FROM generate_series(1, 503) i
        """, (user,))
        ids = [r["id"] for r in conn.execute("SELECT id FROM memories ORDER BY id")]
        conn.execute("UPDATE memories SET archived_at=now() WHERE id=%s", (ids[0],))
        conn.execute("UPDATE memories SET deleted_at=now() WHERE id=%s", (ids[1],))
        conn.execute("""
            INSERT INTO entities(name,normalized_name,created_by,updated_by)
            SELECT 'Node ' || i,'node ' || i,'test','test' FROM generate_series(1,501) i
        """)
        first = knowledge.map_page("entities")
        final = knowledge.map_page("entities", first["next"])
        a, b = first["rows"][0]["id"], final["rows"][0]["id"]
        assert len(first["rows"]) == 500 and len(final["rows"]) == 1
        conn.execute("""
            INSERT INTO memory_entity_links(memory_id, entity_id, role)
            VALUES (%s,%s,'mentions'),(%s,%s,'about')
        """, (ids[-1], b, ids[-1], b))
        conn.execute("""
            INSERT INTO entity_relations(from_entity_id,to_entity_id,relation_type,source_memory_id,created_by)
            SELECT %s,%s,'uses',id,'test' FROM memories
        """, (a, b))
        page = knowledge.map_page("memories", owner_id=user)
        end = knowledge.map_page("memories", page["next"], owner_id=user)
        assert page["profile"]["memories"] == 501 and end["profile"] is None
        assert [row["id"] for row in page["rows"] + end["rows"]] == ids[2:]
        assert not end["next"] and end["rows"][0]["entity_ids"] == [b]
        assert page["rows"][0]["entity_ids"] == [] and end["rows"][0]["mine"]
        assert "content" not in end["rows"][0]
        archived = knowledge.map_page("memories", include_archived=True)["rows"][0]
        assert archived["id"] == ids[0] and archived["archived"] and not archived["mine"]
        links = knowledge.map_page("relations")
        last = knowledge.map_page("relations", links["next"])
        assert {r["source_memory_id"] for r in links["rows"] + last["rows"]} == set(ids[2:])
        assert all(r["from_entity_id"] == a and r["to_entity_id"] == b for r in links["rows"])
        new_project()
        for section in ("memories", "entities", "relations"):
            assert not knowledge.map_page(section, owner_id=user, include_archived=True)["rows"]
        conn.rollback()
