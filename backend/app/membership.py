"""Project membership. Site administration never follows from a project role."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.database import connect, current_project_id, project_scope
from app.security import ADMIN_SCOPES, Principal

READ = {"memory:read", "document:read", "mcp:use"}
EDIT = READ | {"memory:write", "document:write", "memory:delete_request", "capture:write"}
MANAGE = EDIT | {"audit:read", "metrics:read", "members:manage"}
ROLE_SCOPES = {
    "legacy": READ | {"memory:write"},
    "viewer": READ,
    "editor": EDIT,
    "admin": MANAGE,
    "owner": MANAGE | {"memory:delete_approve"},
}


class Invitation(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    role: Literal["owner", "admin", "editor", "viewer"]


def role_for(conn, user_id, *, lock=False):
    user = conn.execute("SELECT is_admin FROM users WHERE id=%s AND is_active", (user_id,)).fetchone()
    if not user:
        return None
    if user["is_admin"]:
        return "site"
    query = """SELECT role FROM project_memberships
               WHERE user_id=%s AND project_id=%s AND revoked_at IS NULL AND accepted_at IS NOT NULL"""
    row = conn.execute(query + (" FOR SHARE" if lock else ""), (user_id, current_project_id())).fetchone()
    return row["role"] if row else None


def allowed(role):
    return ADMIN_SCOPES if role == "site" else ROLE_SCOPES.get(role, set())


def constrain_bearer(principal):
    if not principal or not principal.user_id:
        return principal  # explicitly provisioned service credentials
    with project_scope(principal.project_id), connect() as conn:
        principal.scopes &= allowed(role_for(conn, principal.user_id))
    return principal if principal.scopes else None


def personal_projects(principal, pending=False):
    with connect() as conn:
        conn.execute("SELECT set_config('engram.list_user', %s, true)", (principal.user_id,))
        return conn.execute("""
            SELECT p.id,p.slug,p.name,p.created_at,m.role FROM projects p
            JOIN project_memberships m ON m.project_id=p.id
            WHERE m.user_id=%s AND m.revoked_at IS NULL AND (m.accepted_at IS NULL)=%s
              AND (m.accepted_at IS NOT NULL OR m.invited_at>now()-interval '7 days')
            ORDER BY p.created_at,p.id
        """, (principal.user_id, pending)).fetchall()


def session(principal):
    if principal.auth_type != "session" or not principal.user_id:
        raise HTTPException(403, "Browser session required")


def manager(conn, principal):
    session(principal)
    role = role_for(conn, principal.user_id)
    if role not in {"site", "owner", "admin"}:
        raise HTTPException(403, "Project management permission required")
    return role


def roster(principal):
    with connect() as conn:
        manager(conn, principal)
        return conn.execute("""
            SELECT u.username,m.role,m.invited_at,m.accepted_at FROM project_memberships m
            JOIN users u ON m.user_id=u.id
            WHERE m.project_id=%s AND m.revoked_at IS NULL ORDER BY u.username
        """, (current_project_id(),)).fetchall()


def _audit(conn, principal, action, user, role):
    conn.execute("""
        INSERT INTO audit_log(actor,action,entity_type,entity_id,new_data)
        VALUES (%s,%s,'project_member',%s,jsonb_build_object('role',%s::text))
    """, (principal.actor, "membership." + action, user, role))


def accept(principal, project_id):
    session(principal)
    with project_scope(project_id), connect() as conn:
        row = conn.execute("""
            UPDATE project_memberships SET accepted_at=now()
            WHERE user_id=%s AND project_id=%s AND accepted_at IS NULL AND revoked_at IS NULL
                AND invited_at>now()-interval '7 days' RETURNING role
        """, (principal.user_id, project_id)).fetchone()
        if not row:
            raise HTTPException(404, "Invitation unavailable")
        _audit(conn, principal, "accepted", principal.user_id, row["role"])
        return row


def change(principal: Principal, username: str, role=None):
    project = current_project_id()
    with connect() as conn:
        conn.execute("SELECT id FROM projects WHERE id=%s FOR UPDATE", (project,))
        actor = manager(conn, principal)
        target = conn.execute("""
            SELECT u.id,u.is_admin,m.role,m.accepted_at FROM users u
            LEFT JOIN project_memberships m ON m.user_id=u.id AND m.project_id=%s AND m.revoked_at IS NULL
            WHERE u.username=%s AND (u.is_active OR m.role IS NOT NULL)
        """, (project, username)).fetchone()
        if not target or (role is None and not target["role"]):
            raise HTTPException(404, "Account or membership unavailable")
        user = target["id"]
        if target["is_admin"] or str(user) == principal.user_id:
            raise HTTPException(403, "Cannot modify this account")
        restricted = {"admin", "owner"}
        if actor == "admin" and (role in restricted or target["role"] in restricted):
            raise HTTPException(403, "Owner required")
        if actor != "site" and (role == "owner" or target["role"] == "owner"):
            raise HTTPException(403, "Site administrator required")
        if role and role == target["role"] and target["accepted_at"]:
            return {"role": role, "pending": False}
        if role:
            conn.execute("""
                INSERT INTO project_memberships(project_id,user_id,role) VALUES (%s,%s,%s)
                ON CONFLICT (project_id,user_id) DO UPDATE SET role=excluded.role,
                    accepted_at=CASE WHEN project_memberships.revoked_at IS NULL
                        THEN project_memberships.accepted_at END, invited_at=now(), revoked_at=NULL
            """, (project, user, role))
        else:
            conn.execute("UPDATE project_memberships SET revoked_at=now() WHERE user_id=%s AND project_id=%s",
                         (user, project))
        if target["role"]:
            params = (user, project)
            if role is None:
                conn.execute("DELETE FROM activation_consent WHERE user_id=%s AND project_id=%s", params)
            conn.execute("UPDATE api_keys SET revoked_at=now() WHERE owner_id=%s AND project_id=%s AND revoked_at IS NULL", params)
            conn.execute("UPDATE oauth_authorization_codes SET consumed_at=now() WHERE user_id=%s AND project_id=%s AND consumed_at IS NULL", params)
            conn.execute("UPDATE oauth_consents SET revoked_at=now() WHERE user_id=%s AND project_id=%s AND revoked_at IS NULL", params)
            conn.execute("UPDATE oauth_access_tokens SET revoked_at=now() WHERE user_id=%s AND project_id=%s AND revoked_at IS NULL", params)
            conn.execute("UPDATE oauth_refresh_tokens SET revoked_at=now() WHERE user_id=%s AND project_id=%s AND revoked_at IS NULL", params)
        pending = bool(role and not target["accepted_at"])
        _audit(conn, principal, "invited" if pending else "changed" if role else "revoked", user, role or target["role"])
        return {"role": role, "pending": pending}
