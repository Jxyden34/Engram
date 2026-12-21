from app.preferences import chat_model as selected_chat_model
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from redis import Redis
from rq import Queue

from app.chatgpt_import import _ollama_json
from app.config import settings
from app.database import connect, current_project_id, project_job
from app.embeddings import embed_literal
from app.util import json_text

KNOWLEDGE_SYSTEM = """Extract a knowledge graph from one durable memory.
Return ONLY JSON:
{
  "entities":[{"name":"canonical name","entity_type":"person|server|device|project|company|software|place|organisation|concept|other","description":"brief description","aliases":[]}],
  "relations":[{"from":"entity name","to":"entity name","relation_type":"short verb phrase","confidence":0.0}],
  "events":[{"title":"event title","description":"brief description","event_type":"deployment|upgrade|employment|education|travel|purchase|decision|milestone|incident|other","occurred_at":"ISO-8601 or null","ended_at":"ISO-8601 or null","importance":1,"confidence":0.0,"entity_names":[]}]
}
Use only supported facts. Do not invent dates. Relationship names must match extracted entities. Events are only things that happened or changed. Never extract secrets or authentication material."""


def queue():
    return Queue("document-ingest", connection=Redis.from_url(settings().redis_url))


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())[:300]


def _slug(value: str | None, default: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or default).strip().lower()).strip("-")
    return (value or default)[:80]


def _dt(value: Any):
    if not value:
        return None
    try:
        s = str(value).strip()
        if len(s) == 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            s += "T00:00:00+00:00"
        parsed = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def queue_memory_enrichment(memory_id: str, actor: str = "system:knowledge", *, expected_at: datetime | None = None):
    with connect() as conn:
        memory = conn.execute("""
            SELECT id, updated_at FROM memories
            WHERE id=%s AND deleted_at IS NULL AND archived_at IS NULL FOR UPDATE
        """, (memory_id,)).fetchone()
        if not memory:
            return None
        if expected_at is not None:
            if expected_at != memory["updated_at"]:
                raise HTTPException(status_code=409, detail="Source changed. Run a fresh scan.")
            active = conn.execute("""
                SELECT * FROM knowledge_enrichment WHERE memory_id=%s AND memory_updated_at=%s
                  AND model_name=%s AND status IN ('queued','processing','ready')
            """, (memory_id, expected_at, settings().chat_model)).fetchone()
            if active:
                return dict(active)
        row = conn.execute(
            """
            INSERT INTO knowledge_enrichment(memory_id,memory_updated_at,status,model_name,queued_at)
            VALUES (%s,%s,'queued',%s,now())
            ON CONFLICT (memory_id) DO UPDATE SET
              memory_updated_at=EXCLUDED.memory_updated_at,status='queued',model_name=EXCLUDED.model_name,
              error_message=NULL,queued_at=now()
            RETURNING *
            """,
            (memory_id, memory["updated_at"], selected_chat_model()),
        ).fetchone()
        conn.commit()
    try:
        queue().enqueue("app.knowledge.enrich_memory_job", memory_id, actor, job_timeout="30m",
                        meta={"project_id": current_project_id()})
    except Exception:
        with connect() as conn:
            conn.execute("""
                UPDATE knowledge_enrichment SET status='failed',error_message='Queue unavailable'
                WHERE memory_id=%s AND queued_at=%s AND status='queued'
            """, (memory_id, row["queued_at"]))
        raise HTTPException(status_code=503, detail="Enrichment queue unavailable") from None
    return dict(row)


def queue_all(actor: str):
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT m.id FROM memories m
            LEFT JOIN knowledge_enrichment k ON k.memory_id=m.id
            WHERE m.deleted_at IS NULL AND (m.valid_to IS NULL OR m.valid_to > now())
              AND (k.memory_id IS NULL OR k.memory_updated_at < m.updated_at OR k.status='failed')
            ORDER BY m.updated_at DESC
            """
        ).fetchall()
    count = 0
    for row in rows:
        if queue_memory_enrichment(str(row["id"]), actor):
            count += 1
    return {"queued": count}


def _upsert_entity(conn, item: dict[str, Any], owner_id: str | None, actor: str):
    name = str(item.get("name") or "").strip()[:300]
    if not name:
        return None
    entity_type = _slug(item.get("entity_type"), "other")
    description = str(item.get("description") or "").strip()[:2000] or None
    aliases = sorted({str(x).strip()[:300] for x in (item.get("aliases") or []) if str(x).strip()})[:30]
    vector = embed_literal(f"{name}\n{description or ''}")
    row = conn.execute(
        """
        INSERT INTO entities(owner_id,name,normalized_name,entity_type,description,aliases,embedding,created_by,updated_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s::vector,%s,%s)
        ON CONFLICT (project_id,normalized_name,entity_type) DO UPDATE SET
          description=COALESCE(EXCLUDED.description,entities.description),
          aliases=(SELECT ARRAY(SELECT DISTINCT x FROM unnest(entities.aliases || EXCLUDED.aliases) x)),
          embedding=EXCLUDED.embedding,updated_by=EXCLUDED.updated_by,updated_at=now()
        RETURNING *
        """,
        (owner_id, name, _norm(name), entity_type, description, aliases, vector, actor, actor),
    ).fetchone()
    return dict(row)


@project_job
def enrich_memory_job(memory_id: str, actor: str = "system:knowledge"):
    with connect() as conn:
        memory = conn.execute(
            """
            SELECT id,owner_id,title,content,memory_type,tags,source_type,source_ref,
                   valid_from,valid_to,updated_at
            FROM memories WHERE id=%s AND deleted_at IS NULL
            """,
            (memory_id,),
        ).fetchone()
        if not memory:
            return
        conn.execute("UPDATE knowledge_enrichment SET status='processing',started_at=now(),error_message=NULL WHERE memory_id=%s", (memory_id,))
        conn.commit()

    try:
        data = _ollama_json(KNOWLEDGE_SYSTEM, f"""Title: {memory['title']}
Type: {memory['memory_type']}
Tags: {', '.join(memory['tags'] or [])}
Valid from: {memory['valid_from'] or 'unknown'}
Valid to: {memory['valid_to'] or 'current/unknown'}
Content:\n{memory['content']}""")
        entities = data.get("entities", []) if isinstance(data, dict) else []
        relations = data.get("relations", []) if isinstance(data, dict) else []
        events = data.get("events", []) if isinstance(data, dict) else []

        with connect() as conn:
            current = conn.execute("""
                SELECT updated_at FROM memories WHERE id=%s AND deleted_at IS NULL
                  AND archived_at IS NULL FOR UPDATE
            """, (memory_id,)).fetchone()
            if not current or current["updated_at"] != memory["updated_at"]:
                return
            conn.execute("DELETE FROM memory_entity_links WHERE memory_id=%s", (memory_id,))
            conn.execute("DELETE FROM entity_relations WHERE source_memory_id=%s", (memory_id,))
            conn.execute("DELETE FROM events WHERE source_memory_id=%s", (memory_id,))
            entity_map = {}
            for raw in entities[:50] if isinstance(entities, list) else []:
                if not isinstance(raw, dict):
                    continue
                entity = _upsert_entity(conn, raw, str(memory["owner_id"]) if memory["owner_id"] else None, actor)
                if entity:
                    entity_map[_norm(entity["name"])] = entity
                    conn.execute("INSERT INTO memory_entity_links(memory_id,entity_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (memory_id, entity["id"]))

            relation_count = 0
            for rel in relations[:100] if isinstance(relations, list) else []:
                if not isinstance(rel, dict):
                    continue
                left = entity_map.get(_norm(str(rel.get("from") or "")))
                right = entity_map.get(_norm(str(rel.get("to") or "")))
                if not left or not right or left["id"] == right["id"]:
                    continue
                try:
                    confidence = max(0.0, min(1.0, float(rel.get("confidence", 0.9))))
                except Exception:
                    confidence = 0.9
                conn.execute(
                    """
                    INSERT INTO entity_relations(from_entity_id,to_entity_id,relation_type,confidence,source_memory_id,valid_from,valid_to,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (from_entity_id,to_entity_id,relation_type,source_memory_id)
                    WHERE source_memory_id IS NOT NULL DO UPDATE SET confidence=EXCLUDED.confidence,valid_from=EXCLUDED.valid_from,valid_to=EXCLUDED.valid_to,updated_at=now()
                    """,
                    (left["id"], right["id"], _slug(rel.get("relation_type"), "related-to"), confidence, memory_id, memory["valid_from"], memory["valid_to"], actor),
                )
                relation_count += 1

            event_count = 0
            for event in events[:40] if isinstance(events, list) else []:
                if not isinstance(event, dict):
                    continue
                title = str(event.get("title") or "").strip()[:300]
                if not title:
                    continue
                description = str(event.get("description") or "").strip()[:5000] or None
                occurred = _dt(event.get("occurred_at"))
                ended = _dt(event.get("ended_at"))
                try: importance = max(1, min(10, int(event.get("importance", 5))))
                except Exception: importance = 5
                try: confidence = max(0.0, min(1.0, float(event.get("confidence", 0.85))))
                except Exception: confidence = 0.85
                vector = embed_literal(f"{title}\n{description or ''}")
                row = conn.execute(
                    """
                    INSERT INTO events(owner_id,title,description,event_type,occurred_at,ended_at,importance,confidence,source_type,source_ref,source_memory_id,embedding,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'memory',%s,%s,%s::vector,%s)
                    ON CONFLICT (source_memory_id,lower(title),coalesce(occurred_at,'1970-01-01'::timestamptz))
                    WHERE source_memory_id IS NOT NULL DO UPDATE SET description=EXCLUDED.description,event_type=EXCLUDED.event_type,ended_at=EXCLUDED.ended_at,importance=EXCLUDED.importance,confidence=EXCLUDED.confidence,embedding=EXCLUDED.embedding,updated_at=now()
                    RETURNING id
                    """,
                    (memory["owner_id"], title, description, _slug(event.get("event_type"), "event"), occurred, ended, importance, confidence, str(memory_id), memory_id, vector, actor),
                ).fetchone()
                if row:
                    event_count += 1
                    for name in event.get("entity_names") or []:
                        entity = entity_map.get(_norm(str(name)))
                        if entity:
                            conn.execute("INSERT INTO event_entities(event_id,entity_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (row["id"], entity["id"]))

            conn.execute(
                """
                UPDATE knowledge_enrichment SET status='ready',memory_updated_at=%s,model_name=%s,
                  entity_count=%s,relation_count=%s,event_count=%s,completed_at=now(),error_message=NULL
                WHERE memory_id=%s
                """,
                (memory["updated_at"], selected_chat_model(), len(entity_map), relation_count, event_count, memory_id),
            )
            conn.commit()
    except Exception as exc:
        with connect() as conn:
            conn.execute("UPDATE knowledge_enrichment SET status='failed',error_message=%s,completed_at=now() WHERE memory_id=%s", (str(exc)[:4000], memory_id))
            conn.commit()
        raise


def _graph_profile(conn, owner_id):
    return conn.execute("""
        SELECT u.username, coalesce(nullif(trim(u.display_name), ''),u.username) AS display_name,
               (SELECT count(*) FROM memories WHERE owner_id=u.id AND deleted_at IS NULL
                  AND archived_at IS NULL) AS memories,
               (SELECT count(*) FROM documents WHERE owner_id=u.id AND deleted_at IS NULL) AS documents,
               (SELECT count(*) FROM events WHERE owner_id=u.id) AS events,
               (SELECT count(DISTINCT l.entity_id) FROM memory_entity_links l
                  JOIN memories m ON m.id=l.memory_id WHERE m.owner_id=u.id
                  AND m.deleted_at IS NULL AND m.archived_at IS NULL) AS entities
        FROM users u WHERE u.id=%s AND u.is_active
    """, (owner_id,)).fetchone()


def map_page(section, after=None, *, owner_id=None, include_archived=False):
    """Independent UUID cursors preserve links across batches and disconnected memories."""
    size = 500
    with connect() as conn:
        profile = None
        if section == "memories":
            if owner_id and after is None:
                profile = _graph_profile(conn, owner_id)
            rows = conn.execute("""
                SELECT m.id, m.title, m.memory_type, m.updated_at, m.importance,
                       m.archived_at IS NOT NULL AS archived,
                       coalesce(m.owner_id=%s::uuid, false) AS mine,
                       ARRAY(SELECT DISTINCT l.entity_id FROM memory_entity_links l
                             WHERE l.memory_id=m.id ORDER BY l.entity_id) AS entity_ids
                FROM memories m
                WHERE m.deleted_at IS NULL AND (%s OR m.archived_at IS NULL)
                  AND (%s::uuid IS NULL OR m.id > %s)
                ORDER BY m.id LIMIT %s
            """, (owner_id, include_archived, after, after, size + 1)).fetchall()
        elif section == "entities":
            rows = conn.execute("""
                SELECT id, name, entity_type, aliases, description FROM entities
                WHERE (%s::uuid IS NULL OR id > %s)
                ORDER BY id LIMIT %s
            """, (after, after, size + 1)).fetchall()
        elif section == "relations":
            rows = conn.execute("""
                SELECT r.id, r.from_entity_id, r.to_entity_id, r.relation_type,
                       r.confidence::float8 AS confidence, r.source_memory_id
                FROM entity_relations r
                WHERE (%s::uuid IS NULL OR r.id > %s)
                  AND (r.source_memory_id IS NULL OR EXISTS (
                    SELECT 1 FROM memories m WHERE m.id=r.source_memory_id
                      AND m.deleted_at IS NULL AND (%s OR m.archived_at IS NULL)))
                ORDER BY r.id LIMIT %s
            """, (after, after, include_archived, size + 1)).fetchall()
        else:
            raise ValueError("Unknown map section")
    return {"rows": rows[:size], "next": rows[size - 1]["id"] if len(rows) > size else None,
            "profile": profile}


def graph(limit: int = 60, offset: int = 0, entity_type: str | None = None, *,
          owner_id: str | None = None, only_mine: bool = False):
    limit = min(max(limit, 5), 240)
    offset = max(0, offset)
    with connect() as conn:
        profile = _graph_profile(conn, owner_id) if owner_id else None
        # Aggregate each side separately. Joining raw edges and mentions multiplies hub rows.
        nodes = conn.execute("""
            WITH mentions AS (
                SELECT l.entity_id, count(DISTINCT l.memory_id) AS n,
                       count(DISTINCT l.memory_id) FILTER (WHERE m.owner_id=%s::uuid) AS owned
                FROM memory_entity_links l JOIN memories m ON m.id=l.memory_id
                WHERE m.deleted_at IS NULL AND m.archived_at IS NULL GROUP BY l.entity_id
            ), endpoints AS (
                SELECT from_entity_id AS entity_id FROM entity_relations
                UNION ALL SELECT to_entity_id FROM entity_relations
            ), degrees AS (
                SELECT entity_id, count(*) AS n FROM endpoints GROUP BY entity_id
            )
            SELECT e.id,e.name,e.entity_type,e.description,e.aliases,
                   coalesce(m.n,0) AS memory_count,coalesce(d.n,0) AS relation_count,
                   coalesce(m.owned,0) AS my_memory_count
            FROM entities e LEFT JOIN mentions m ON m.entity_id=e.id
            LEFT JOIN degrees d ON d.entity_id=e.id
            WHERE (%s::text IS NULL OR e.entity_type=%s)
              AND (NOT %s OR m.owned > 0)
            ORDER BY coalesce(m.n,0)+coalesce(d.n,0) DESC,e.updated_at DESC,e.id
            LIMIT %s OFFSET %s
        """, (owner_id, entity_type or None, entity_type or None, only_mine, limit + 1, offset)).fetchall()
        ids = [row["id"] for row in nodes[:limit]]
        edges = conn.execute("""
            SELECT r.id,r.from_entity_id,r.to_entity_id,r.relation_type,
                   r.confidence::float8 AS confidence,a.name AS from_name,b.name AS to_name
            FROM entity_relations r JOIN entities a ON a.id=r.from_entity_id
            JOIN entities b ON b.id=r.to_entity_id
            WHERE r.from_entity_id=ANY(%s::uuid[]) AND r.to_entity_id=ANY(%s::uuid[])
            ORDER BY r.confidence DESC, r.id LIMIT %s
        """, (ids, ids, max(300, limit * 3))).fetchall()
    result = {"nodes": nodes[:limit], "edges": edges, "has_more": len(nodes) > limit}
    if profile:
        result["profile"] = profile
    else:
        for node in result["nodes"]:
            node.pop("my_memory_count", None)
    return result


def search_knowledge(query: str, limit: int, *, result_type: str | None = None,
                     since=None, until=None) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            WITH query AS (SELECT websearch_to_tsquery('english', %s) AS terms),
            knowledge AS (
                SELECT id, 'entity' AS result_type, name AS title,
                       coalesce(description, '') AS content, updated_at,
                       setweight(to_tsvector('english', name), 'A') ||
                       to_tsvector('english', concat_ws(' ', description, array_to_string(aliases, ' '))) AS searchable
                FROM entities
                UNION ALL
                SELECT e.id, 'event', e.title, coalesce(e.description, ''),
                       coalesce(e.occurred_at, e.created_at),
                       setweight(to_tsvector('english', e.title), 'A') ||
                       to_tsvector('english', coalesce(e.description, ''))
                FROM events e
                WHERE e.source_memory_id IS NULL OR EXISTS (
                    SELECT 1 FROM memories m
                    WHERE m.id=e.source_memory_id AND m.deleted_at IS NULL
                      AND m.archived_at IS NULL
                )
            )
            SELECT id, result_type, title, content, updated_at,
                   ts_rank_cd(searchable, terms, 32) AS retrieval_score
            FROM knowledge CROSS JOIN query WHERE searchable @@ terms
              AND (%s::text IS NULL OR result_type=%s)
              AND (%s::date IS NULL OR updated_at >= (%s::date::timestamp AT TIME ZONE 'UTC'))
              AND (%s::date IS NULL OR updated_at < ((%s::date + 1)::timestamp AT TIME ZONE 'UTC'))
            ORDER BY retrieval_score DESC, updated_at DESC, id LIMIT %s
            """,
            (query, result_type, result_type, since, since, until, until, limit),
        ).fetchall()
    return [
        {**row, "match_reasons": ["entity name, alias or description" if row["result_type"] == "entity"
                                   else "event title or description"]}
        for row in rows
    ]


def list_entities(limit: int = 150):
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT e.id,e.name,e.entity_type,e.description,e.aliases,count(DISTINCT mel.memory_id) AS memory_count
            FROM entities e LEFT JOIN memory_entity_links mel ON mel.entity_id=e.id
            GROUP BY e.id ORDER BY count(DISTINCT mel.memory_id) DESC,e.updated_at DESC LIMIT %s
            """, (min(max(limit,1),250),)).fetchall()
    out=[]
    for row in rows:
        item=dict(row); item["memory_count"] = int(item["memory_count"] or 0); out.append(item)
    return out


def get_entity(entity_id: str, offset: int = 0, limit: int = 100):
    offset, limit = max(0, offset), max(1, min(100, limit))
    with connect() as conn:
        entity = conn.execute("SELECT * FROM entities WHERE id=%s", (entity_id,)).fetchone()
        if not entity:
            raise HTTPException(status_code=404, detail="Entity not found")
        linked = conn.execute("""
            WITH page AS (
                SELECT m.id,m.title,m.memory_type,m.importance,m.source_type,m.updated_at,
                       min(l.role) AS role
                FROM memory_entity_links l JOIN memories m ON m.id=l.memory_id
                WHERE l.entity_id=%s AND m.deleted_at IS NULL AND m.archived_at IS NULL
                GROUP BY m.id ORDER BY m.updated_at DESC,m.id LIMIT %s OFFSET %s
            ), conflicts AS (
                SELECT nearest_memory_id FROM candidate_memories
                WHERE status='pending' AND comparison='conflicts'
                UNION ALL SELECT nearest_memory_id FROM document_candidate_memories
                WHERE status='pending' AND comparison='conflicts'
            )
            SELECT p.*, (SELECT count(*) FROM memory_versions v WHERE v.memory_id=p.id) AS versions,
                   coalesce(c.n,0) AS conflicts
            FROM page p LEFT JOIN (
                SELECT nearest_memory_id, count(*) AS n FROM conflicts GROUP BY nearest_memory_id
            ) c ON c.nearest_memory_id=p.id
            ORDER BY p.updated_at DESC,p.id
        """, (entity_id, limit + 1, offset)).fetchall()
        relations = conn.execute("""
            SELECT r.id,r.relation_type,r.confidence::float8 AS confidence,
                   a.name AS from_name,b.name AS to_name,m.id AS source_memory_id,m.title AS source_title
            FROM entity_relations r JOIN entities a ON a.id=r.from_entity_id
            JOIN entities b ON b.id=r.to_entity_id
            LEFT JOIN memories m ON m.id=r.source_memory_id
                AND m.deleted_at IS NULL AND m.archived_at IS NULL
            WHERE r.from_entity_id=%s OR r.to_entity_id=%s
            ORDER BY r.updated_at DESC,r.id LIMIT %s OFFSET %s
        """, (entity_id, entity_id, limit + 1, offset)).fetchall()
    return {**entity, "memories": linked[:limit], "relations": relations[:limit],
            "has_more": len(linked) > limit or len(relations) > limit}


def create_entity(payload: dict[str, Any], actor: str, owner_id: str | None):
    with connect() as conn:
        row = _upsert_entity(conn, payload, owner_id, actor); conn.commit()
    if not row: raise HTTPException(status_code=400, detail="Entity name required")
    return row


def list_events(limit: int = 300):
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT e.id,e.title,e.description,e.event_type,e.occurred_at,e.ended_at,e.importance,e.confidence,e.source_memory_id,e.created_at,
                   COALESCE(array_agg(DISTINCT en.name) FILTER (WHERE en.id IS NOT NULL),'{}') AS entities
            FROM events e LEFT JOIN event_entities ee ON ee.event_id=e.id LEFT JOIN entities en ON en.id=ee.entity_id
            GROUP BY e.id ORDER BY COALESCE(e.occurred_at,e.created_at) DESC LIMIT %s
            """, (min(max(limit,1),500),)).fetchall()
    out=[]
    for row in rows:
        item=dict(row); item["confidence"] = float(item["confidence"]); out.append(item)
    return out


def create_event(payload: dict[str, Any], actor: str, owner_id: str | None):
    title=str(payload.get("title") or "").strip()[:300]
    if not title: raise HTTPException(status_code=400, detail="Title required")
    description=str(payload.get("description") or "").strip() or None
    vector=embed_literal(f"{title}\n{description or ''}")
    with connect() as conn:
        row=conn.execute(
            """
            INSERT INTO events(owner_id,title,description,event_type,occurred_at,ended_at,importance,confidence,source_type,source_ref,metadata,embedding,created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'manual',NULL,%s::jsonb,%s::vector,%s) RETURNING *
            """,
            (owner_id,title,description,_slug(payload.get("event_type"),"event"),payload.get("occurred_at"),payload.get("ended_at"),payload.get("importance",5),payload.get("confidence",1.0),json_text(payload.get("metadata",{})),vector,actor),
        ).fetchone(); conn.commit()
    return dict(row)
