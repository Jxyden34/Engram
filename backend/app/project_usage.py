"""Private activation timestamps and project memory limits."""
from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.database import connect, current_project_id
from app.util import json_text


class Limits(BaseModel):
    memory_limit: int | None = Field(ge=1, le=100000000)
    user_limit: int | None = Field(ge=1, le=100000000)


def _session(p):
    if p.auth_type not in {"session", "mobile"} or not p.user_id:
        raise HTTPException(403, "Account session required")


def status(p):
    _session(p)
    with connect() as conn:
        return conn.execute("""
            SELECT count(*) AS memories, count(*) FILTER(WHERE owner_id=%s) AS mine,
                (SELECT memory_limit FROM project_limits) AS memory_limit,
                (SELECT user_limit FROM project_limits) AS user_limit,
                EXISTS(SELECT 1 FROM activation_consent WHERE user_id=%s) AS consent,
                EXISTS(SELECT 1 FROM activation_consent WHERE user_id=%s AND retrieved_at IS NOT NULL) AS activated
            FROM memories WHERE deleted_at IS NULL
        """, (p.user_id,p.user_id,p.user_id)).fetchone()


def configure(p, limits):
    if not p.is_admin or p.auth_type != "session":
        raise HTTPException(403, "Administrator browser session required")
    with connect() as conn:
        conn.execute("""
            INSERT INTO project_limits(memory_limit,user_limit) VALUES (%s,%s)
            ON CONFLICT(project_id) DO UPDATE SET memory_limit=excluded.memory_limit,user_limit=excluded.user_limit
        """, (limits.memory_limit,limits.user_limit))
        conn.execute("""INSERT INTO audit_log(actor,action,entity_type,entity_id,new_data)
                        VALUES (%s,'project.limits','project',%s,%s::jsonb)""",
                     (p.actor, current_project_id(), json_text(limits.model_dump())))
    return status(p)


def consent(p, enabled):
    _session(p)
    with connect() as conn:
        if enabled:
            conn.execute("INSERT INTO activation_consent(user_id) VALUES (%s) ON CONFLICT DO NOTHING", (p.user_id,))
        else:
            conn.execute("DELETE FROM activation_consent WHERE user_id=%s", (p.user_id,))
    return status(p)


def retrieved(p, ids):
    if p.auth_type not in {"session", "mobile"} or not p.user_id or not ids:
        return
    with connect() as conn:
        conn.execute("""
            UPDATE activation_consent a SET retrieved_at=now()
            WHERE a.user_id=%s AND a.retrieved_at IS NULL AND EXISTS (
              SELECT 1 FROM memories m WHERE m.id=ANY(%s::uuid[]) AND m.owner_id=a.user_id
                AND m.created_at>=a.consented_at AND m.deleted_at IS NULL AND m.archived_at IS NULL
            )
        """, (p.user_id,ids))
