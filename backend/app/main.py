from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID
from time import perf_counter, monotonic
from starlette.concurrency import run_in_threadpool

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from urllib.parse import quote
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from mcp.server.transport_security import TransportSecuritySettings

from app import memories
from app import intelligence
from app import health as health_checks
from app import knowledge
from app import connectors
from app import oauth
from app import disaster_recovery as dr
from app import projects
from app import memory_agent
from app import ask
from app import reflection
from app import licensing
from app import consolidation
from app import telegram_notifications as telegram
from app import notifications
from app import observability
from app import document_memory_import as doc_mem
from app.audit import log
from app.capture import create_capture, create_screenshot
from app.chatgpt_import import (
    accept_candidate,
    accept_safe_candidates,
    candidate_stats,
    create_import_job,
    list_candidates,
    list_eligible_documents,
    list_jobs,
    reject_candidate,
    update_candidate,
)
from app.config import settings
from app.database import connect, current_project_id, project_scope
from app import membership, source_auth, media, project_usage
import psycopg
from app.documents import bulk_upload, get_document, list_documents, minio_client, read_limited, search_chunks, upload, upload_photo
from app.mcp_server import mcp, mcp_principal
from app.rate_limit import check_rate
from app.request_limits import RequestLimitMiddleware
from app.util import json_text
from app.schemas import (
    LicenseActivation,
    ApiKeyCreate,
    ArchiveRequest,
    PinRequest,
    ClusterDraftRequest,
    ClusterApproveRequest,
    CandidateUpdate,
    CaptureCreate,
    ChatImportCreate,
    ConnectorCreate,
    ConnectorUpdate,
    AgentScheduleUpdate,
    CrossProjectSearchRequest,
    GmailOAuthStart,
    GmailBackfillRequest,
    DeleteRequest,
    LoginRequest,
    MemoryCreate,
    MemorySupersede,
    EntityCreate,
    EventCreate,
    MemoryUpdate,
    OAuthClientCreate,
    OAuthClientUpdate,
    ProjectCreate,
    ProjectRetentionUpdate,
    RejectRequest,
    RelationCreate,
    SearchRequest,
    AskRequest,
    ReflectRequest,
    BriefCreate,
    AgentApprove,

    ContextRequest,
    ConflictCompareRequest,
    ConflictResolveRequest,
    SafeAcceptRequest,
)
from app.security import (
    ADMIN_SCOPES,
    CSRF_COOKIE,
    SESSION_COOKIE,
    api_key_principal,
    bearer_principal,
    client_ip,
    authenticate,
    create_session,
    generate_api_key,
    require,
    sha256,
    revoke_session,
    session_principal,
    validate_csrf,
    validate_csrf_value,
    verify_password,
)


_PROCESS_START = monotonic()

cfg = settings()

security = TransportSecuritySettings(
    allowed_hosts=[cfg.public_host, f"{cfg.public_host}:*", "localhost", "localhost:*", "127.0.0.1:*"],
    allowed_origins=[cfg.public_origin],
)
mcp_app = mcp.streamable_http_app(
    json_response=True,
    stateless_http=True,
    transport_security=security,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Engram API",
    version="3.5.2",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
from app.business_routes import router as business_router
app.include_router(business_router)
from app.reminders import router as reminder_router
app.include_router(reminder_router)
from app.dream_lab import router as dream_router
app.include_router(dream_router)

app.add_middleware(RequestLimitMiddleware)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    try:
        if path.startswith("/api/v1/"):
            check_rate(request, "api", 240, 60)

        if path.startswith("/oauth/"):
            check_rate(request, "oauth", 120, 60)
        if path == "/api/webhooks/github":
            check_rate(request, "github_webhook", 120, 60)

        if path in {"/api/v1/auth/login", "/api/v1/mobile/login", "/api/v1/team/accept", "/api/v1/setup/bootstrap"}:
            check_rate(request, "login", 12, 300)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)

    if path.startswith("/api/v1/") and path not in {"/api/v1/auth/login", "/api/v1/mobile/login", "/api/v1/team/accept", "/api/v1/setup/bootstrap"}:
        try:
            validate_csrf(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})



    token = None
    selected_project = None
    if path.startswith("/api/v1/") and path not in {
        "/api/v1/auth/login", "/api/v1/auth/logout", "/api/v1/auth/me", "/api/v1/projects",
        "/api/v1/mobile/login", "/api/v1/mobile/logout", "/api/v1/invitations",
        "/api/v1/license", "/api/v1/edition", "/api/v1/team/accept", "/api/v1/branding", "/api/v1/setup/status", "/api/v1/setup/bootstrap",
    }:
        try:
            principal = authenticate(request)
            selected_project = projects.resolve_project(
                principal, request.headers.get("x-engram-project") or request.cookies.get("engram_project")
            )
            request.state.scoped_principal = principal
            if path.startswith("/api/v1/imports/"):
                require(request, "document:read")
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    if path == "/mcp" or path.startswith("/mcp/"):
        resource_metadata = oauth.protected_resource_metadata_url()
        base_scope = "mcp:use memory:read document:read"
        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "OAuth Bearer token or API key required for MCP"},
                headers={
                    "WWW-Authenticate": (
                        f'Bearer resource_metadata="{resource_metadata}", '
                        f'scope="{base_scope}"'
                    )
                },
            )

        p = bearer_principal(auth[7:].strip(), oauth.mcp_resource())
        if not p:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or expired MCP token"},
                headers={
                    "WWW-Authenticate": (
                        'Bearer error="invalid_token", '
                        f'resource_metadata="{resource_metadata}", '
                        f'scope="{base_scope}"'
                    )
                },
            )

        required = {"mcp:use"}
        if request.headers.get("Mcp-Method", "").lower() == "tools/call":
            tool_scope = {
                "memory_search": "memory:read",
                "memory_context": "memory:read",
                "memory_get": "memory:read",
                "memory_relations": "memory:read",
                "document_search": "document:read",
                "memory_add": "memory:write",
                "memory_update": "memory:write",
                "memory_request_delete": "memory:delete_request",
            }.get(request.headers.get("Mcp-Name", ""))
            if tool_scope:
                required.add(tool_scope)

        missing = sorted(required - p.scopes)
        if missing:
            wanted = " ".join(sorted(required))
            return JSONResponse(
                status_code=403,
                content={"detail": f"Missing MCP scope(s): {', '.join(missing)}"},
                headers={
                    "WWW-Authenticate": (
                        'Bearer error="insufficient_scope", '
                        f'scope="{wanted}", '
                        f'resource_metadata="{resource_metadata}"'
                    )
                },
            )
        try:
            if path.startswith("/api/v1/imports/"):
                require(request, "document:read")
            selected_project = projects.resolve_project(p, request.headers.get("x-engram-project"))
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        token = mcp_principal.set(p)

    try:
        with project_scope(selected_project or current_project_id()):
            if licensing.is_product_request(path):
                try:
                    licensing.require_commercial_license()
                except HTTPException as exc:
                    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
            started, status = perf_counter(), 500
            try:
                try:
                    response = await call_next(request)
                except psycopg.Error as exc:
                    if exc.sqlstate != "P3702":
                        raise
                    response = JSONResponse(status_code=409, content={"detail": "Project or member memory limit reached"})
                status = response.status_code
                return response
            finally:
                if selected_project and path.startswith('/api/v1/') and path not in {'/api/v1/observability', '/api/v1/metrics'}:
                    await run_in_threadpool(observability.observe,'api',perf_counter()-started,status>=400)
    finally:
        if token is not None:
            mcp_principal.reset(token)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[cfg.public_origin],
    allow_origin_regex=r"^chrome-extension://[a-z]{32}$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Engram-Project", "Mcp-*", "Last-Event-ID"],
    expose_headers=["Mcp-Session-Id", "WWW-Authenticate"],
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "engram", "version": "3.5.2", "uptime_seconds": max(0, int(monotonic() - _PROCESS_START))}


def license_admin(request: Request):
    principal = authenticate(request)
    if not principal.is_admin or principal.auth_type not in {"session", "mobile"}:
        raise HTTPException(403, "An administrator session is required")
    return principal


@app.get("/api/v1/edition")
def edition_status():
    return licensing.public_status()


@app.get("/api/v1/license")
def license_status(request: Request):
    license_admin(request)
    return licensing.status()


@app.put("/api/v1/license")
def license_activate(body: LicenseActivation, request: Request):
    principal = license_admin(request)
    result = licensing.activate(body.mode, body.license_key, principal.actor)
    log(principal.actor, "license.update", "installation", result["installation_id"],
        request=request, new_data={"mode": result["mode"], "license_id": result["license_id"]})
    return result


@app.get('/api/v1/observability')
def operational_metrics(request: Request):
    p = require(request,'audit:read')
    if not p.is_admin or p.auth_type != 'session':
        raise HTTPException(status_code=403,detail='Administrator session required')
    return observability.snapshot()


@app.get("/api/v1/metrics")
def prometheus_metrics(request: Request):
    require(request, "metrics:read")
    return Response(observability.prometheus_metrics(), media_type="text/plain; version=0.0.4; charset=utf-8")


def _check_login(body: LoginRequest):
    with connect() as conn:
        user = conn.execute(
            """
            SELECT id, username, display_name, password_hash, is_admin, is_active
            FROM users WHERE lower(username)=lower(%s)
            """,
            (body.username,),
        ).fetchone()

    if not user or not user["is_active"] or not verify_password(user["password_hash"], body.password):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return user


@app.post("/api/v1/auth/login")
def login(body: LoginRequest, request: Request, response: Response):
    user = _check_login(body)

    session_token, csrf_token = create_session(str(user["id"]), request)
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
        max_age=cfg.session_ttl_hours * 3600,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        httponly=False,
        secure=cfg.cookie_secure,
        samesite="lax",
        max_age=cfg.session_ttl_hours * 3600,
        path="/",
    )

    with connect() as conn:
        conn.execute("UPDATE users SET last_login_at=now() WHERE id=%s", (user["id"],))
        conn.commit()

    log(f"user:{user['username']}", "login", "session", request=request)
    return {
        "id": str(user["id"]),
        "username": user["username"],
        "display_name": user["display_name"],
        "is_admin": user["is_admin"],
    }


@app.post("/api/v1/mobile/login")
def mobile_login(body: LoginRequest, request: Request, response: Response):
    user = _check_login(body)
    token, _ = create_session(str(user["id"]), request, mobile=True)
    response.headers["Cache-Control"] = "no-store"
    with connect() as conn:
        conn.execute("UPDATE users SET last_login_at=now() WHERE id=%s", (user["id"],))
        conn.commit()
    log(f"user:{user['username']}", "mobile.login", "session", request=request)
    return {
        "token": token,
        "expires_in": cfg.mobile_session_ttl_days * 86400,
        "username": user["username"],
        "is_admin": user["is_admin"],
    }


@app.post("/api/v1/mobile/logout")
def mobile_logout(request: Request):
    p = authenticate(request)
    authorization = request.headers.get("authorization", "")
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    if p.auth_type != "mobile" or not token.startswith("mb_mobile_"):
        raise HTTPException(status_code=403, detail="Mobile session required")
    revoke_session(token)
    log(p.actor, "mobile.logout", "session", request=request)
    return {"ok": True}


@app.post("/api/v1/auth/logout")
def logout(request: Request, response: Response):
    p = authenticate(request)
    revoke_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    log(p.actor, "logout", "session", request=request)
    return {"ok": True}


@app.get("/api/v1/auth/me")
def me(request: Request):
    p = authenticate(request)
    try:
        selected = projects.resolve_project(p, request.headers.get("x-engram-project") or request.cookies.get("engram_project"))
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        selected = None
        p.scopes = set()
    return {
        "actor": p.actor,
        "user_id": p.user_id,
        "username": p.username,
        "is_admin": p.is_admin,
        "scopes": sorted(p.scopes),
        "project_id": selected,
    }


@app.get("/api/v1/invitations")
def pending_invitations(request: Request):
    principal = authenticate(request)
    membership.session(principal)
    return membership.personal_projects(principal, pending=True)


@app.post("/api/v1/invitations")
def accept_invitation(project_id: UUID, request: Request):
    return membership.accept(authenticate(request), str(project_id))


@app.get("/api/v1/project/usage")
def project_usage_status(request: Request):
    return project_usage.status(require(request, "memory:read"))


@app.put("/api/v1/project/limits")
def project_limits(body: project_usage.Limits, request: Request):
    return project_usage.configure(require(request, "memory:write"), body)


@app.put("/api/v1/project/activation")
def project_activation(enabled: bool, request: Request):
    return project_usage.consent(require(request, "memory:read"), enabled)


@app.get("/api/v1/project/members")
def project_members(request: Request):
    return membership.roster(authenticate(request))


@app.put("/api/v1/project/members")
def invite_member(body: membership.Invitation, request: Request):
    return membership.change(authenticate(request), body.username, body.role)


@app.delete("/api/v1/project/members")
def revoke_member(username: str, request: Request):
    return membership.change(authenticate(request), username)


@app.get("/api/v1/projects")
def project_list(request: Request):
    return projects.list_projects(require(request, "memory:read"))


@app.post("/api/v1/projects", status_code=201)
def project_create(body: ProjectCreate, request: Request):
    p = require(request, "memory:write")
    row = projects.create_project(body.name, body.slug, p)
    log(p.actor, "project.created", "project", str(row["id"]), request, new_data=row)
    return row


@app.post("/api/v1/projects/search")
def project_search(body: CrossProjectSearchRequest, request: Request):
    p = require(request, "memory:read")
    results = projects.search_across(
        p, [str(project_id) for project_id in body.project_ids],
        body.query, body.limit, body.memory_type, body.include_historical,
    )
    log(p.actor, "project.cross_search", "project", current_project_id(), request,
        new_data={"project_ids": [str(value) for value in body.project_ids], "result_count": len(results)})
    return results


@app.get("/api/v1/projects/{project_id}/retention")
def project_retention(project_id: UUID, request: Request):
    principal = require(request, "memory:read")
    if not principal.is_admin or principal.auth_type != "session":
        raise HTTPException(status_code=403, detail="Administrator session required")
    return projects.get_retention(str(project_id))


@app.put("/api/v1/projects/{project_id}/retention")
def project_retention_update(project_id: UUID, body: ProjectRetentionUpdate, request: Request):
    principal = require(request, "memory:write")
    if not principal.is_admin or principal.auth_type != "session":
        raise HTTPException(status_code=403, detail="Administrator session required")
    return projects.set_retention(str(project_id), body.retention_days, principal.actor)


@app.get("/api/v1/agent/proposals")
def agent_proposals(request: Request, status: str = "pending", limit: int = 100):
    require(request, "memory:read")
    return memory_agent.list_proposals(status, limit)


@app.get("/api/v1/agent/runs")
def agent_runs(request: Request, limit: int = 20):
    require(request, "memory:read")
    return memory_agent.list_runs(limit)


@app.get("/api/v1/agent/schedule")
def agent_schedule(request: Request):
    require(request, "memory:read")
    return memory_agent.get_schedule()


@app.put("/api/v1/agent/schedule")
def agent_schedule_update(body: AgentScheduleUpdate, request: Request):
    p = require(request, "memory:write")
    if not p.is_admin or p.auth_type != "session":
        raise HTTPException(status_code=403, detail="Administrator session required")
    result = memory_agent.set_schedule(body.enabled, body.interval_hours)
    log(p.actor, "agent.schedule_updated", "project", current_project_id(), request, new_data=result)
    return result


@app.post("/api/v1/agent/scan")
def agent_scan(request: Request):
    p = require(request, "memory:write")
    run = memory_agent.create_run("manual")
    result = memory_agent.run_scan(str(run["id"]))
    log(p.actor, "agent.scan", "project", current_project_id(), request,
        new_data={"run_id": str(run["id"]), **result})
    return result


@app.post("/api/v1/agent/proposals/{proposal_id}/dismiss")
def agent_dismiss(proposal_id: str, request: Request):
    p = require(request, "memory:write")
    row = memory_agent.dismiss(proposal_id, p.actor)
    log(p.actor, "agent.proposal_dismissed", "agent_proposal", proposal_id, request)
    return row


@app.post("/api/v1/agent/proposals/{proposal_id}/draft")
def agent_draft(proposal_id: str, request: Request):
    p = require(request, "memory:write")
    draft = memory_agent.draft_consolidation(proposal_id)
    log(p.actor, "agent.draft_created", "agent_proposal", proposal_id, request,
        new_data={"safe_to_merge": draft["safe_to_merge"]})
    return draft


@app.post("/api/v1/agent/proposals/{proposal_id}/approve")
def agent_approve(proposal_id: str, body: AgentApprove, request: Request):
    p = require(request, "memory:write")
    row = memory_agent.approve(proposal_id, p.actor, body.model_dump())
    log(p.actor, "agent.proposal_approved", "agent_proposal", proposal_id, request, new_data=row)
    return row


@app.get("/api/v1/stats")
def stats(request: Request):
    require(request, "memory:read")
    with connect() as conn:
        return {
            "memories": conn.execute("SELECT count(*) AS n FROM memories WHERE deleted_at IS NULL AND archived_at IS NULL AND (valid_to IS NULL OR valid_to > now())").fetchone()["n"],
            "entities": conn.execute("SELECT count(*) AS n FROM entities").fetchone()["n"],
            "events": conn.execute("SELECT count(*) AS n FROM events").fetchone()["n"],
            "documents": conn.execute("SELECT count(*) AS n FROM documents WHERE deleted_at IS NULL").fetchone()["n"],
            "pending_deletions": conn.execute("SELECT count(*) AS n FROM deletion_requests WHERE status='pending'").fetchone()["n"],
            "api_keys": conn.execute("SELECT count(*) AS n FROM api_keys WHERE revoked_at IS NULL AND project_id=%s", (current_project_id(),)).fetchone()["n"],
            "types": [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT memory_type, count(*) AS count
                    FROM memories
                    WHERE deleted_at IS NULL
                    GROUP BY memory_type
                    ORDER BY count(*) DESC
                    LIMIT 12
                    """
                ).fetchall()
            ],
            "recent": [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, title, memory_type, importance, updated_at
                    FROM memories
                    WHERE deleted_at IS NULL
                    ORDER BY updated_at DESC
                    LIMIT 8
                    """
                ).fetchall()
            ],
        }


@app.get("/api/v1/memories")
def memory_list(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    memory_type: str | None = None,
    tag: str | None = None,
    include_deleted: bool = False,
    include_historical: bool = False,
    include_archived: bool = False,
):
    p = require(request, "memory:read")
    if include_deleted and not p.is_admin:
        raise HTTPException(status_code=403, detail="Admin required for trash")
    return memories.list_memories(
        min(max(limit, 1), 100),
        max(offset, 0),
        memory_type,
        tag,
        include_deleted,
        include_historical,
        include_archived,
    )


@app.post("/api/v1/memories", status_code=201)
def memory_create(body: MemoryCreate, request: Request):
    p = require(request, "memory:write")
    row = memories.create(body.model_dump(), p.actor, p.user_id)
    log(p.actor, "memory.created", "memory", str(row["id"]), request, new_data=row)
    return row


@app.get("/api/v1/memories/time-capsule")
def memory_time_capsule(request: Request, exclude_id: UUID | None = None):
    """Read-only, project-scoped memory resurfacing for the Memories page."""
    require(request, "memory:read")
    return memories.time_capsule(str(exclude_id) if exclude_id else None)



@app.get("/api/v1/memories/{memory_id}")
def memory_get(memory_id: str, request: Request):
    p = require(request, "memory:read")
    row = memories.get(memory_id)
    project_usage.retrieved(p, [str(row["id"])])
    return row


@app.patch("/api/v1/memories/{memory_id}")
def memory_update(memory_id: str, body: MemoryUpdate, request: Request):
    p = require(request, "memory:write")
    row, old, reason = memories.update(memory_id, body.model_dump(exclude_unset=True), p.actor)
    log(p.actor, "memory.updated", "memory", memory_id, request, reason, old, row)
    return row


@app.post("/api/v1/memories/{memory_id}/supersede", status_code=201)
def memory_supersede(memory_id: str, body: MemorySupersede, request: Request):
    p = require(request, "memory:write")
    row, old = memories.supersede(memory_id, body.model_dump(exclude_unset=True), p.actor, p.user_id)
    log(p.actor, "memory.superseded", "memory", memory_id, request, body.reason, old, row)
    return row


@app.get("/api/v1/memories/{memory_id}/versions")
def memory_versions(memory_id: str, request: Request):
    p = require(request, "memory:read")
    return memories.versions(memory_id, include_deleted=p.is_admin)


@app.get("/api/v1/memories/{memory_id}/relations")
def memory_relations(memory_id: str, request: Request):
    require(request, "memory:read")
    return memories.relations(memory_id)


@app.post("/api/v1/memories/{memory_id}/relations")
def relation_create(memory_id: str, body: RelationCreate, request: Request):
    p = require(request, "memory:write")
    row = memories.add_relation(memory_id, body.target_memory_id, body.relation_type, p.actor)
    log(p.actor, "relation.created", "memory_relation", str(row["id"]), request, new_data=row)
    return row


@app.post("/api/v1/ask")
def ask_memories(body: AskRequest, request: Request):
    require(request, "memory:read")
    check_rate(request, "ask", 6, 60)
    return ask.answer(body.question, body.memory_type, body.since, body.until, source_type=body.source_type)


@app.post('/api/v1/memories/{memory_id}/pin')
def memory_pin(memory_id: UUID, body: PinRequest, request: Request):
    p = require(request,'memory:write')
    return memories.set_pinned(str(memory_id),body.pinned,body.expected_updated_at,p.actor)


@app.post('/api/v1/memories/{memory_id}/archive')
def memory_archive(memory_id: UUID, body: ArchiveRequest, request: Request):
    p = require(request,'memory:write')
    row = memories.set_archived(str(memory_id),body.archived,body.expected_updated_at,p.actor,body.reason)
    return row


@app.get('/api/v1/lifecycle/actions')
def lifecycle_actions(request: Request, memory_id: UUID | None = None):
    require(request,'memory:read')
    return memories.recent_lifecycle(str(memory_id) if memory_id else None)


@app.post('/api/v1/lifecycle/actions/{action_id}/undo')
def lifecycle_undo(action_id: UUID, body: DeleteRequest, request: Request):
    p = require(request,'memory:write')
    return memories.undo_lifecycle(str(action_id),p.actor,body.reason)


@app.post("/api/v1/search")
def search(body: SearchRequest, request: Request):
    p = require(request, "memory:read")
    results = []
    if body.result_type in {None, "memory"}:
        results = intelligence.search_memories(
            body.query, body.limit, body.memory_type, body.include_historical,
            include_archived=body.include_archived, source_type=body.source_type,
            since=body.since, until=body.until, min_importance=body.min_importance,
            min_confidence=body.min_confidence, entity_id=body.entity_id,
        )
    memory_only = any(value is not None for value in (
        body.memory_type, body.min_importance, body.min_confidence, body.entity_id,
    ))
    if not memory_only and body.include_documents and "document:read" in p.scopes and body.result_type in {None, "document_chunk"}:
        limit = body.limit if body.result_type else max(3, body.limit // 2)
        documents = search_chunks(body.query, limit, source_type=body.source_type, since=body.since, until=body.until)
        for item in documents:
            item["retrieval_score"] = round(0.8 * max(0, float(item.get("semantic_score") or 0)) + 0.2 * min(1, float(item.get("lexical_score") or 0)), 4)
            item["match_reasons"] = ["document excerpt"]
        results.extend(documents)
    if not memory_only and not body.source_type and body.include_knowledge and body.result_type in {None, "entity", "event"}:
        results.extend(knowledge.search_knowledge(body.query, body.limit, result_type=body.result_type,
                                                  since=body.since, until=body.until))
    results.sort(key=lambda item: item.get("retrieval_score", 0), reverse=True)
    visible = results[:body.limit]
    project_usage.retrieved(p, [str(item["id"]) for item in visible if item.get("result_type") == "memory"])
    return visible


@app.post("/api/v1/intelligence/context")
def memory_context(body: ContextRequest, request: Request):
    p = require(request, "memory:read")
    return intelligence.build_context(body.query, body.max_chars,
                                      body.include_documents and "document:read" in p.scopes)


@app.post('/api/v1/intelligence/reflect')
def reflect_memories(body: ReflectRequest, request: Request):
    require(request, 'memory:read')
    if body.include_documents:
        require(request,'document:read')
    check_rate(request, 'reflect', 3, 60)
    return reflection.reflect(body.question, body.budget,include_documents=body.include_documents,reasoning=body.reasoning,as_of=body.as_of)


@app.get('/api/v1/intelligence/clusters')
def list_clusters(request:Request):
    require(request,'memory:read')
    return consolidation.list_drafts()


@app.post('/api/v1/intelligence/clusters',status_code=201)
def create_cluster(body:ClusterDraftRequest,request:Request):
    p = require(request,'memory:write')
    check_rate(request,'cluster_draft',3,60)
    result = consolidation.create_draft(body.memory_ids,p.actor)
    log(p.actor,'cluster.drafted','project_brief',result['id'],request)
    return result


@app.get('/api/v1/intelligence/clusters/{draft_id}')
def get_cluster(draft_id:UUID,request:Request):
    require(request,'memory:read')
    return consolidation.get_draft(str(draft_id))


@app.post('/api/v1/intelligence/clusters/{draft_id}/approve')
def approve_cluster(draft_id:UUID,body:ClusterApproveRequest,request:Request):
    p = require(request,'memory:write')
    result = consolidation.approve(str(draft_id),body,p.actor)
    log(p.actor,'cluster.accepted','project_brief',str(draft_id),request,new_data=result)
    return result


@app.get('/api/v1/intelligence/briefs')
def list_project_briefs(request: Request):
    p = require(request, 'memory:read')
    return reflection.list_briefs(allow_documents='document:read' in p.scopes)


@app.post('/api/v1/intelligence/briefs', status_code=201)
def save_project_brief(body: BriefCreate, request: Request):
    p = require(request, 'memory:write')
    if body.include_documents or any(source.kind == 'document_chunk' for source in body.sources):
        require(request,'document:read')
    result = reflection.save_brief(body, p.actor)
    log(p.actor, 'brief.created', 'project_brief', str(result['id']), request)
    return result


@app.get('/api/v1/intelligence/briefs/{brief_id}')
def get_project_brief(brief_id: UUID, request: Request):
    p = require(request, 'memory:read')
    return reflection.get_brief(str(brief_id),allow_documents='document:read' in p.scopes)


@app.delete('/api/v1/intelligence/briefs/{brief_id}')
def delete_project_brief(brief_id: UUID, request: Request):
    p = require(request, 'memory:write')
    reflection.get_brief(str(brief_id),allow_documents='document:read' in p.scopes)
    result = reflection.delete_brief(str(brief_id))
    log(p.actor, 'brief.deleted', 'project_brief', str(brief_id), request)
    return result


@app.post('/api/v1/intelligence/briefs/{brief_id}/refresh')
def refresh_project_brief(brief_id: UUID, request: Request):
    p = require(request,'memory:read')
    check_rate(request,'reflect',3,60)
    return reflection.refresh_brief(str(brief_id),allow_documents='document:read' in p.scopes)


@app.get("/api/v1/intelligence/conflict-candidates")
def conflict_candidates(request: Request, limit: int = 20):
    require(request, "memory:read")
    return intelligence.candidate_conflicts(max(1, min(limit, 30)))


@app.post("/api/v1/intelligence/compare")
def conflict_compare(body: ConflictCompareRequest, request: Request):
    require(request, "memory:read")
    return intelligence.compare_memories(body.first_id, body.second_id)


@app.post("/api/v1/intelligence/resolve")
def conflict_resolve(body: ConflictResolveRequest, request: Request):
    p = require(request, "memory:write")
    result = intelligence.resolve_conflict(body.first_id, body.second_id, body.current_id, p.actor, body.reason)
    log(p.actor, "memory.conflict_resolved", "memory", body.current_id, request, body.reason, new_data=result)
    return result


@app.post("/api/v1/memories/{memory_id}/request-delete", status_code=202)
def request_delete(memory_id: str, body: DeleteRequest, request: Request):
    p = require(request, "memory:delete_request")
    row, old = memories.request_delete(memory_id, p.actor, body.reason)
    log(p.actor, "memory.deletion_requested", "memory", memory_id, request, body.reason, old_data=old)
    return row


@app.get("/api/v1/deletion-requests")
def deletion_requests(request: Request):
    require(request, "memory:delete_approve")
    return memories.list_delete_requests()


@app.post("/api/v1/deletion-requests/{request_id}/approve")
def approve_delete(request_id: str, request: Request):
    p = require(request, "memory:delete_approve")
    result, old, reason = memories.approve_delete(request_id, p.actor)
    log(p.actor, "memory.soft_deleted", "memory", result["memory_id"], request, reason, old_data=old)
    return result


@app.post("/api/v1/deletion-requests/{request_id}/reject")
def reject_delete(request_id: str, body: RejectRequest, request: Request):
    p = require(request, "memory:delete_approve")
    result = memories.reject_delete(request_id, p.actor, body.reason)
    log(p.actor, "memory.deletion_rejected", "memory", str(result["memory_id"]), request, body.reason)
    return result


@app.post("/api/v1/memories/{memory_id}/restore")
def restore_memory(memory_id: str, request: Request):
    p = require(request, "memory:delete_approve")
    row, old = memories.restore(memory_id, p.actor)
    log(p.actor, "memory.restored", "memory", memory_id, request, old_data=old, new_data=row)
    return row


@app.get("/api/v1/documents")
def documents_list(request: Request):
    require(request, "document:read")
    return list_documents()


@app.post("/api/v1/documents", status_code=202)
async def documents_upload(request: Request, file: UploadFile = File(...)):
    p = require(request, "document:write")
    row = await upload(file, p.actor, p.user_id)
    log(p.actor, "document.uploaded", "document", str(row["id"]), request, new_data=row)
    return row


@app.post("/api/v1/documents/recordings", status_code=202)
async def recording_upload(request: Request, file: UploadFile = File(...)):
    from app.documents import store_bytes
    p = require(request, "document:write")
    media.cipher()
    raw = await read_limited(file, min(media.LIMIT, cfg.max_upload_mb * 1024 * 1024))
    row = await run_in_threadpool(store_bytes, raw, file.filename, file.content_type, p.actor, p.user_id,
                                  source_type="recording", source_metadata={"processing": "local-only"})
    log(p.actor, "recording.uploaded", "document", str(row["id"]), request)
    return row


@app.get("/api/v1/documents/{document_id}/transcript")
def recording_transcript(document_id: UUID, request: Request):
    require(request, "document:read")
    doc = get_document(str(document_id))
    if doc["source_type"] != "recording" or doc["status"] != "ready":
        raise HTTPException(404, "Transcript unavailable")
    with connect() as conn:
        rows = conn.execute("SELECT content FROM document_chunks WHERE document_id=%s ORDER BY chunk_index",
                            (document_id,)).fetchall()
    return JSONResponse({"text": "\n".join(r["content"] for r in rows)}, headers={"Cache-Control": "no-store"})


@app.post("/api/v1/documents/{document_id}/retry", status_code=202)
def retry_document(document_id: UUID, request: Request):
    from app.documents import queue_document
    p = require(request, "document:write")
    with connect() as conn:
        row = conn.execute("""
            UPDATE documents SET status='queued',extraction_error=NULL WHERE id=%s AND status='failed'
              AND deleted_at IS NULL AND NOT (source_metadata ? 'original_removed') RETURNING id
        """, (document_id,)).fetchone()
    if not row:
        raise HTTPException(409, "Only failed documents with an original can be retried")
    queue_document(str(document_id))
    log(p.actor, "document.retried", "document", str(document_id), request)
    return {"queued": True}


@app.post("/api/v1/documents/photos", status_code=202)
async def documents_photo_upload(request: Request, file: UploadFile = File(...)):
    """Authenticated, project-scoped, locally processed photo ingestion."""
    p = require(request, "document:write")
    row = await upload_photo(file, p.actor, p.user_id)
    log(p.actor, "document.photo_uploaded", "document", str(row["id"]), request,
        new_data={"filename": row["filename"], "source_type": row["source_type"]})
    return row


@app.post("/api/v1/documents/bulk", status_code=202)
async def documents_bulk_upload(
    request: Request,
    files: list[UploadFile] = File(...),
):
    p = require(request, "document:write")
    result = await bulk_upload(files, p.actor, p.user_id)
    log(
        p.actor,
        "document.bulk_uploaded",
        "document_batch",
        request=request,
        new_data=result["summary"],
    )
    return result


@app.get("/api/v1/documents/{document_id}/preview")
def document_image_preview(document_id: str, request: Request):
    """Inline view of image source bytes, subject to existing document permission."""
    require(request, "document:read")
    doc = get_document(document_id)
    suffix = PurePosixPath(doc["filename"]).suffix.lower()
    mime = (doc.get("content_type") or "").lower()
    if (suffix == ".png" and mime == "image/png"):
        media_type = mime
    elif (suffix in {".jpg", ".jpeg"} and mime == "image/jpeg"):
        media_type = mime
    else:
        raise HTTPException(status_code=415, detail="Only PNG/JPEG sources support image preview")
    obj = minio_client().get_object(cfg.minio_bucket, doc["object_key"])

    def stream():
        try:
            for chunk in obj.stream(1024 * 1024):
                yield chunk
        finally:
            obj.close()
            obj.release_conn()

    return StreamingResponse(
        stream(), media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


@app.get("/api/v1/documents/{document_id}/download")
def document_download(document_id: str, request: Request):
    require(request, "document:read")
    doc = get_document(document_id)
    if doc.get("source_type") == "recording":
        if doc["source_metadata"].get("original_removed"):
            raise HTTPException(410, "Recording retention period ended")
        obj = minio_client().get_object(cfg.minio_bucket, doc["object_key"])
        try:
            raw = media.unlock(obj.read(media.LIMIT+28), str(doc["id"]))
        finally:
            obj.close()
            obj.release_conn()
        return Response(raw, media_type=doc["content_type"], headers={
            "Content-Disposition": "attachment; filename=recording" + PurePosixPath(doc["filename"]).suffix.lower(),
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
    obj = minio_client().get_object(cfg.minio_bucket, doc["object_key"])

    def stream():
        try:
            for chunk in obj.stream(1024 * 1024):
                yield chunk
        finally:
            obj.close()
            obj.release_conn()

    return StreamingResponse(
        stream(),
        media_type=doc["content_type"] or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{doc["filename"].split("/")[-1]}"'},
    )


@app.get("/api/v1/imports/chatgpt/documents")
def chatgpt_eligible_documents(request: Request):
    require(request, "document:read")
    return list_eligible_documents()


@app.get("/api/v1/imports/chatgpt/jobs")
def chatgpt_jobs(request: Request):
    require(request, "memory:read")
    return list_jobs()


@app.post("/api/v1/imports/chatgpt/jobs", status_code=202)
def chatgpt_create_job(body: ChatImportCreate, request: Request):
    p = require(request, "memory:write", "document:read")
    row = create_import_job(body.source_document_id, p.actor, p.user_id)
    log(
        p.actor,
        "chatgpt_import.created",
        "chat_import_job",
        str(row["id"]),
        request,
        new_data={
            "source_document_id": body.source_document_id,
            "model_name": row.get("model_name"),
        },
    )
    return row


@app.get("/api/v1/imports/chatgpt/candidates/stats")
def chatgpt_candidate_stats(request: Request):
    require(request, "memory:read")
    return candidate_stats()


@app.get("/api/v1/imports/chatgpt/candidates")
def chatgpt_candidates(
    request: Request,
    status: str = "pending",
    comparison: str | None = None,
    limit: int = 200,
    offset: int = 0,
):
    require(request, "memory:read")
    if status not in {"pending", "accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid candidate status")
    if comparison and comparison not in {"new", "duplicate", "related", "updates", "conflicts"}:
        raise HTTPException(status_code=400, detail="Invalid comparison")
    return list_candidates(
        status=status,
        comparison=comparison,
        limit=min(max(limit, 1), 500),
        offset=max(offset, 0),
    )


@app.patch("/api/v1/imports/chatgpt/candidates/{candidate_id}")
def chatgpt_candidate_update(candidate_id: str, body: CandidateUpdate, request: Request):
    p = require(request, "memory:write")
    row = update_candidate(candidate_id, body.model_dump(exclude_unset=True))
    log(
        p.actor,
        "candidate_memory.updated",
        "candidate_memory",
        candidate_id,
        request,
        new_data={
            "title": row.get("title"),
            "memory_type": row.get("memory_type"),
            "comparison": row.get("comparison"),
        },
    )
    return row


@app.post("/api/v1/imports/chatgpt/candidates/{candidate_id}/accept")
def chatgpt_candidate_accept(candidate_id: str, request: Request):
    p = require(request, "memory:write")
    memory = accept_candidate(candidate_id, p.actor)
    log(
        p.actor,
        "candidate_memory.accepted",
        "candidate_memory",
        candidate_id,
        request,
        new_data={"accepted_memory_id": str(memory["id"])},
    )
    return memory


@app.post("/api/v1/imports/chatgpt/candidates/{candidate_id}/reject")
def chatgpt_candidate_reject(candidate_id: str, request: Request):
    p = require(request, "memory:write")
    result = reject_candidate(candidate_id, p.actor)
    log(
        p.actor,
        "candidate_memory.rejected",
        "candidate_memory",
        candidate_id,
        request,
    )
    return result


@app.post("/api/v1/imports/chatgpt/candidates/accept-safe")
def chatgpt_accept_safe(body: SafeAcceptRequest, request: Request):
    p = require(request, "memory:write")
    result = accept_safe_candidates(p.actor, body.import_job_id)
    log(
        p.actor,
        "candidate_memory.accepted_safe_batch",
        "candidate_memory_batch",
        request=request,
        new_data={
            "import_job_id": body.import_job_id,
            "accepted": result["accepted"],
            "errors": len(result["errors"]),
        },
    )
    return result


@app.get("/api/v1/imports/documents/sources")
def document_memory_sources(request: Request):
    require(request, "document:read")
    return doc_mem.list_ready_documents()


@app.get("/api/v1/imports/documents/jobs")
def document_memory_jobs(request: Request):
    require(request, "memory:read")
    return doc_mem.list_jobs()


@app.post("/api/v1/imports/documents/jobs/{document_id}", status_code=202)
def document_memory_create_job(document_id: str, request: Request):
    p = require(request, "memory:write", "document:read")
    row = doc_mem.create_job(document_id, p.actor, p.user_id)
    log(p.actor, "document_memory_import.created", "document_memory_job", str(row["id"]), request)
    return row


@app.post("/api/v1/imports/documents/analyse-all", status_code=202)
def document_memory_analyse_all(request: Request):
    p = require(request, "memory:write", "document:read")
    result = doc_mem.create_jobs_for_all_ready(p.actor, p.user_id)
    log(
        p.actor,
        "document_memory_import.analyse_all",
        "document_memory_batch",
        request=request,
        new_data={
            "queued": result["queued"],
            "skipped": result["skipped"],
            "errors": result["errors"],
        },
    )
    return result


@app.get("/api/v1/imports/documents/candidates")
def document_memory_candidates(
    request: Request,
    status: str = "pending",
    comparison: str | None = None,
    limit: int = 300,
    offset: int = 0,
):
    require(request, "memory:read")
    if status not in {"pending", "accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid candidate status")
    if comparison and comparison not in {"new", "duplicate", "related", "updates", "conflicts"}:
        raise HTTPException(status_code=400, detail="Invalid comparison")
    return doc_mem.list_candidates(
        status=status,
        comparison=comparison,
        limit=min(max(limit, 1), 500),
        offset=max(offset, 0),
    )


@app.patch("/api/v1/imports/documents/candidates/{candidate_id}")
def document_memory_candidate_update(
    candidate_id: str,
    body: CandidateUpdate,
    request: Request,
):
    p = require(request, "memory:write")
    row = doc_mem.update_candidate(candidate_id, body.model_dump(exclude_unset=True))
    log(p.actor, "document_candidate_memory.updated", "document_candidate_memory", candidate_id, request)
    return row


@app.post("/api/v1/imports/documents/candidates/{candidate_id}/accept")
def document_memory_candidate_accept(candidate_id: str, request: Request):
    p = require(request, "memory:write")
    memory = doc_mem.accept_candidate(candidate_id, p.actor)
    log(
        p.actor,
        "document_candidate_memory.accepted",
        "document_candidate_memory",
        candidate_id,
        request,
        new_data={"accepted_memory_id": str(memory["id"])},
    )
    return memory


@app.post("/api/v1/imports/documents/candidates/{candidate_id}/reject")
def document_memory_candidate_reject(candidate_id: str, request: Request):
    p = require(request, "memory:write")
    result = doc_mem.reject_candidate(candidate_id, p.actor)
    log(p.actor, "document_candidate_memory.rejected", "document_candidate_memory", candidate_id, request)
    return result


@app.post("/api/v1/imports/documents/candidates/accept-safe")
def document_memory_accept_safe(request: Request):
    p = require(request, "memory:write")
    result = doc_mem.accept_safe(p.actor)
    log(
        p.actor,
        "document_candidate_memory.accepted_safe_batch",
        "document_candidate_memory_batch",
        request=request,
        new_data={"accepted": result["accepted"], "errors": len(result["errors"])},
    )
    return result


@app.get("/api/v1/knowledge/graph")
def knowledge_graph(request: Request, limit: int = 60, offset: int = 0,
                    entity_type: str | None = None, include_profile: bool = False, only_mine: bool = False):
    principal = require(request, "memory:read")
    # Personal graph totals belong to the signed-in account, never a caller-supplied user ID.
    owner = principal.user_id if (include_profile or only_mine) and principal.auth_type in {"session", "mobile"} else None
    if only_mine and not owner:
        raise HTTPException(status_code=403, detail="Sign in to view your own connections")
    return knowledge.graph(limit, offset, entity_type, owner_id=owner, only_mine=only_mine)


@app.get("/api/v1/knowledge/map/{section}")
def knowledge_map(request: Request, section: Literal["memories", "entities", "relations"],
                  after: UUID | None = None, include_archived: bool = False):
    principal = require(request, "memory:read")
    owner = principal.user_id if principal.auth_type in {"session", "mobile"} else None
    return knowledge.map_page(section, after, owner_id=owner, include_archived=include_archived)


@app.get("/api/v1/knowledge/entities")
def knowledge_entities(request: Request, limit: int = 150):
    require(request, "memory:read")
    return knowledge.list_entities(limit)


@app.post("/api/v1/knowledge/entities", status_code=201)
def knowledge_entity_create(body: EntityCreate, request: Request):
    p = require(request, "memory:write")
    row = knowledge.create_entity(body.model_dump(), p.actor, p.user_id)
    log(p.actor, "entity.created", "entity", str(row["id"]), request, new_data=row)
    return row


@app.get("/api/v1/knowledge/entities/{entity_id}")
def knowledge_entity_get(entity_id: UUID, request: Request, offset: int = 0, limit: int = 100):
    require(request, "memory:read")
    return knowledge.get_entity(str(entity_id), offset, limit)


@app.post("/api/v1/knowledge/refresh/{memory_id}", status_code=202)
def refresh_observed_source(memory_id: UUID, body: AgentApprove, request: Request):
    principal = require(request, "memory:write")
    if set(body.source_updated_at) != {memory_id} or body.title or body.content:
        raise HTTPException(status_code=422, detail="Expected one source timestamp")
    result = knowledge.queue_memory_enrichment(
        str(memory_id), principal.actor, expected_at=body.source_updated_at[memory_id])
    if not result:
        raise HTTPException(status_code=404, detail="Source unavailable")
    log(principal.actor, "knowledge.refresh", "memory", str(memory_id), request,
        new_data={"model": result["model_name"], "status": result["status"]})
    return {"status": result["status"]}


@app.post("/api/v1/knowledge/enrich-all", status_code=202)
def knowledge_enrich_all(request: Request):
    p = require(request, "memory:write")
    result = knowledge.queue_all(p.actor)
    log(p.actor, "knowledge.enrich_all", "knowledge", request=request, new_data=result)
    return result


@app.get("/api/v1/timeline/events")
def timeline_events(request: Request, limit: int = 300):
    require(request, "memory:read")
    return knowledge.list_events(limit)


@app.post("/api/v1/timeline/events", status_code=201)
def timeline_event_create(body: EventCreate, request: Request):
    p = require(request, "memory:write")
    row = knowledge.create_event(body.model_dump(), p.actor, p.user_id)
    log(p.actor, "event.created", "event", str(row["id"]), request, new_data=row)
    return row


@app.get("/api/v1/health/summary")
def memory_health(request: Request):
    require(request, "memory:read")
    return health_checks.summary()


@app.post("/api/webhooks/github", status_code=202, include_in_schema=False)
async def github_webhook(request: Request):
    queued = await run_in_threadpool(
        connectors.process_github_webhook,
        await request.body(),
        request.headers.get("x-hub-signature-256", ""),
        request.headers.get("x-github-event", ""),
    )
    return {"queued": queued}


@app.get("/api/v1/connectors/capabilities")
def connector_capabilities(request: Request):
    require(request, "connector:admin")
    return connectors.capabilities()


@app.post("/api/v1/connectors/gmail/authorize")
def gmail_authorize(body: GmailOAuthStart, request: Request):
    principal = require(request, "connector:admin")
    session = request.cookies.get(SESSION_COOKIE)
    if principal.auth_type != "session" or not principal.user_id or not session:
        raise HTTPException(status_code=403, detail="Gmail authorization requires an administrator browser session")
    return {"authorization_url": connectors.start_gmail_oauth(
        body.model_dump(), principal.actor, principal.user_id, sha256(session)
    )}


@app.get("/api/v1/connectors/gmail/callback", include_in_schema=False)
def gmail_callback(request: Request):
    principal = require(request, "connector:admin")
    session = request.cookies.get(SESSION_COOKIE)
    if principal.auth_type != "session" or not principal.user_id or not session:
        raise HTTPException(status_code=403, detail="Return to Engram in the browser where Gmail setup started")
    state = request.query_params.get("state", "")
    session_hash = sha256(session)
    if request.query_params.get("error"):
        if state:
            connectors.cancel_google_oauth(state, session_hash)
        return RedirectResponse("/connectors?gmail=cancelled", status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    connector_id, email_address = connectors.finish_gmail_oauth(
        state, request.query_params.get("code", ""), session_hash
    )
    log(principal.actor, "connector.consent", "connector", connector_id, request,
        new_data={"connector_type": "gmail", "email_address": email_address})
    return RedirectResponse("/connectors?gmail=connected", status_code=303,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.post("/api/v1/connectors/google-calendar/authorize")
def calendar_authorize(body: dict[str, str], request: Request):
    principal = require(request, "connector:admin")
    session = request.cookies.get(SESSION_COOKIE)
    if principal.auth_type != "session" or not principal.is_admin or not principal.user_id or not session:
        raise HTTPException(status_code=403, detail="Google Calendar requires an administrator browser session")
    return {"authorization_url": connectors.start_google_oauth(
        "google_calendar", body, principal.actor, principal.user_id, sha256(session),
    )}


@app.get("/api/v1/connectors/google-calendar/callback", include_in_schema=False)
def calendar_callback(request: Request):
    principal = require(request, "connector:admin")
    session = request.cookies.get(SESSION_COOKIE)
    if principal.auth_type != "session" or not principal.is_admin or not principal.user_id or not session:
        raise HTTPException(status_code=403, detail="Return to the browser session that started Calendar setup")
    state = request.query_params.get("state", "")
    session_hash = sha256(session)
    if request.query_params.get("error"):
        connectors.cancel_google_oauth(state, session_hash, kind="google_calendar")
        result = "cancelled"
    else:
        connector_id, _ = connectors.finish_google_oauth(
            "google_calendar", state, request.query_params.get("code", ""), session_hash,
        )
        log(principal.actor, "connector.created", "connector", connector_id, request,
            new_data={"connector_type": "google_calendar"})
        result = "connected"
    return RedirectResponse(f"/connectors?calendar={result}", status_code=303,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _source_session(request):
    principal = require(request, "connector:admin")
    session = request.cookies.get(SESSION_COOKIE)
    if principal.auth_type != "session" or not principal.is_admin or not principal.user_id or not session:
        raise HTTPException(403, "Administrator browser session required")
    return principal, sha256(session)


@app.post("/api/v1/connectors/sources/{kind}/authorize")
def source_authorize(kind: str, body: dict[str, str], request: Request):
    principal, session_hash = _source_session(request)
    return {"authorization_url": source_auth.start(kind, body, principal, session_hash)}


@app.get("/api/v1/connectors/sources/{kind}/callback", include_in_schema=False)
def source_callback(kind: str, request: Request):
    principal, session_hash = _source_session(request)
    query = request.query_params
    cid = source_auth.finish(kind, query.get("state", ""), "" if query.get("error") else query.get("code", ""),
                             principal, session_hash)
    result = "connected" if cid else "cancelled"
    return RedirectResponse("/connectors?source=" + result, status_code=303,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.get("/api/v1/connectors")
def connector_list(request: Request):
    require(request, "connector:admin")
    return connectors.list_connectors()


@app.post("/api/v1/connectors", status_code=201)
def connector_create(body: ConnectorCreate, request: Request):
    p = require(request, "connector:admin")
    row = connectors.create_connector(body.model_dump(), p.actor, p.user_id)
    log(
        p.actor,
        "connector.created",
        "connector",
        str(row["id"]),
        request,
        new_data={
            "name": row["name"],
            "connector_type": row["connector_type"],
            "schedule_minutes": row["schedule_minutes"],
        },
    )
    return row


@app.patch("/api/v1/connectors/{connector_id}")
def connector_update(connector_id: str, body: ConnectorUpdate, request: Request):
    p = require(request, "connector:admin")
    row = connectors.update_connector(
        connector_id,
        body.model_dump(exclude_unset=True),
    )
    log(
        p.actor,
        "connector.updated",
        "connector",
        connector_id,
        request,
        new_data={
            "name": row["name"],
            "enabled": row["enabled"],
            "schedule_minutes": row["schedule_minutes"],
        },
    )
    return row


@app.delete("/api/v1/connectors/{connector_id}")
def connector_delete(connector_id: str, request: Request):
    p = require(request, "connector:admin")
    row = connectors.delete_connector(connector_id)
    log(p.actor, "connector.deleted", "connector", connector_id, request)
    return row


@app.post("/api/v1/connectors/{connector_id}/sync", status_code=202)
def connector_sync(connector_id: str, request: Request):
    p = require(request, "connector:admin")
    run = connectors.queue_sync(connector_id)
    log(
        p.actor,
        "connector.sync_queued",
        "connector",
        connector_id,
        request,
        new_data={"run_id": str(run["id"])},
    )
    return run


@app.post("/api/v1/connectors/{connector_id}/gmail-backfill", status_code=202)
def connector_gmail_backfill(connector_id: UUID, body: GmailBackfillRequest, request: Request):
    principal = require(request, "connector:admin")
    dates = (body.start_date.isoformat(), body.end_date.isoformat())
    run = connectors.queue_sync(str(connector_id), backfill=dates)
    log(principal.actor, "connector.gmail_backfill_queued", "connector", str(connector_id), request,
        new_data={"run_id": str(run["id"]), "start_date": dates[0], "end_date": dates[1]})
    return run


@app.get("/api/v1/connectors/runs")
def connector_runs(request: Request, connector_id: str | None = None, limit: int = 100):
    require(request, "connector:admin")
    return connectors.list_runs(connector_id, min(max(limit, 1), 500))


@app.post("/api/v1/capture", status_code=202)
def browser_capture(body: CaptureCreate, request: Request):
    p = require(request, "capture:write")
    row = create_capture(body.model_dump(), p.actor, p.user_id)
    log(
        p.actor,
        "browser.capture",
        "browser_capture",
        str(row["id"]),
        request,
        new_data={
            "capture_type": row["capture_type"],
            "title": row["title"],
            "url": row["url"],
            "document_id": str(row["document_id"]),
        },
    )
    return row


@app.post("/api/v1/capture/screenshot", status_code=202)
async def browser_screenshot(request: Request, file: UploadFile = File(...),
                             title: str = Form(min_length=1, max_length=500),
                             url: str | None = Form(default=None, max_length=4000)):
    principal = require(request, "capture:write")
    try:
        raw = await read_limited(file, min(10, cfg.max_upload_mb) * 1024 * 1024)
        document = await run_in_threadpool(create_screenshot, raw, title, url, principal.actor, principal.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    log(principal.actor, "browser.screenshot", "document", str(document["id"]), request)
    return document


@app.get("/.well-known/oauth-protected-resource")
@app.get("/.well-known/oauth-protected-resource/mcp")
def oauth_resource_metadata():
    return oauth.protected_resource_metadata()


@app.get("/.well-known/oauth-authorization-server")
def oauth_server_metadata():
    return oauth.authorization_server_metadata()


@app.get("/oauth/authorize")
def oauth_authorize_get(request: Request):
    params = {key: value for key, value in request.query_params.items()}
    try:
        authorization = oauth.validate_authorization_request(params)
    except HTTPException as exc:
        # Redirect errors only after the client and redirect URI are known safely.
        client_id = params.get("client_id")
        redirect_uri = params.get("redirect_uri")
        if client_id and redirect_uri:
            try:
                oauth._load_client(client_id, redirect_uri)
                return oauth._redirect_with_params(
                    redirect_uri,
                    {
                        "error": "invalid_request",
                        "error_description": str(exc.detail),
                        "state": params.get("state"),
                        "iss": oauth.issuer(),
                    },
                )
            except HTTPException:
                pass
        raise

    session_token = request.cookies.get(SESSION_COOKIE)
    principal = session_principal(session_token) if session_token else None
    if not principal:
        return_to = request.url.path
        if request.url.query:
            return_to += "?" + request.url.query
        return RedirectResponse(
            "/login?returnTo=" + quote(return_to, safe=""),
            status_code=302,
        )

    csrf = request.cookies.get(CSRF_COOKIE, "")
    project_id = projects.resolve_project(principal, request.cookies.get("engram_project"))
    with connect() as conn:
        project_name = conn.execute("SELECT name FROM projects WHERE id=%s", (project_id,)).fetchone()["name"]
    authorization["project_id"] = project_id
    authorization["project_name"] = project_name
    return oauth.render_consent(
        authorization,
        principal.username or principal.actor,
        csrf,
    )


@app.post("/oauth/authorize")
async def oauth_authorize_post(request: Request):
    form = await request.form()
    data = {key: str(value) for key, value in form.items()}

    session_token = request.cookies.get(SESSION_COOKIE)
    principal = session_principal(session_token) if session_token else None
    if not principal:
        raise HTTPException(status_code=401, detail="Login session required")

    validate_csrf_value(
        session_token,
        request.cookies.get(CSRF_COOKIE),
        data.get("csrf_token"),
    )

    authorization = oauth.validate_authorization_request(data)
    project_id = projects.resolve_project(principal, request.cookies.get("engram_project"))
    if data.get("project_id") != project_id:
        raise HTTPException(status_code=400, detail="Project selection changed; restart authorization")
    if data.get("decision") != "allow":
        return oauth._redirect_with_params(
            authorization["redirect_uri"],
            {
                "error": "access_denied",
                "state": authorization.get("state"),
                "iss": oauth.issuer(),
            },
        )

    with project_scope(project_id):
        code = oauth.create_authorization_code(
            authorization["client_id"],
            principal.user_id,
            authorization["redirect_uri"],
            authorization["scopes"],
            authorization["resource"],
            authorization["code_challenge"],
        )
    log(
        principal.actor,
        "oauth.authorized",
        "oauth_client",
        authorization["client_id"],
        request,
        new_data={
            "scopes": authorization["scopes"],
            "resource": authorization["resource"],
            "project_id": project_id,
        },
    )
    return oauth._redirect_with_params(
        authorization["redirect_uri"],
        {
            "code": code,
            "state": authorization.get("state"),
            "iss": oauth.issuer(),
        },
    )


@app.post("/oauth/token")
async def oauth_token(request: Request):
    form_data = await request.form()
    form = {key: str(value) for key, value in form_data.items()}
    grant_type = form.get("grant_type")

    if grant_type == "authorization_code":
        return oauth.exchange_authorization_code(form)
    if grant_type == "refresh_token":
        return oauth.exchange_refresh_token(form)
    return oauth.oauth_error("unsupported_grant_type", "Only authorization_code and refresh_token are supported")


@app.post("/oauth/revoke")
async def oauth_revoke(request: Request):
    form_data = await request.form()
    return oauth.revoke_token({key: str(value) for key, value in form_data.items()})


@app.post("/oauth/register", status_code=201)
async def oauth_register(request: Request):
    if not cfg.oauth_dcr_enabled:
        raise HTTPException(status_code=404, detail="Dynamic client registration is disabled")
    try:
        body = await request.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="JSON client metadata required")
    return oauth.dynamic_register(body)


@app.get("/api/v1/oauth/summary")
def oauth_admin_summary(request: Request):
    require(request, "oauth:admin")
    return oauth.oauth_summary()


@app.get("/api/v1/oauth/clients")
def oauth_client_list(request: Request):
    require(request, "oauth:admin")
    return oauth.list_clients()


@app.post("/api/v1/oauth/clients", status_code=201)
def oauth_client_create(body: OAuthClientCreate, request: Request):
    p = require(request, "oauth:admin")
    row = oauth.create_static_client(
        body.client_name,
        body.redirect_uris,
        body.allowed_scopes,
        p.actor,
        p.user_id,
    )
    log(
        p.actor,
        "oauth.client_created",
        "oauth_client",
        row["client_id"],
        request,
        new_data={
            "client_name": row["client_name"],
            "redirect_uris": row["redirect_uris"],
            "allowed_scopes": row["allowed_scopes"],
        },
    )
    return row


@app.patch("/api/v1/oauth/clients/{client_id:path}")
def oauth_client_update(client_id: str, body: OAuthClientUpdate, request: Request):
    p = require(request, "oauth:admin")
    row = oauth.update_static_client(
        client_id,
        body.model_dump(exclude_unset=True),
    )
    log(
        p.actor,
        "oauth.client_updated",
        "oauth_client",
        client_id,
        request,
        new_data={
            "client_name": row["client_name"],
            "is_active": row["is_active"],
            "allowed_scopes": row["allowed_scopes"],
        },
    )
    return row


@app.delete("/api/v1/oauth/clients/{client_id:path}")
def oauth_client_revoke(client_id: str, request: Request):
    p = require(request, "oauth:admin")
    row = oauth.revoke_client(client_id)
    log(p.actor, "oauth.client_revoked", "oauth_client", client_id, request)
    return row


@app.get("/api/v1/oauth/grants")
def oauth_grant_list(request: Request):
    require(request, "oauth:admin")
    return oauth.list_consents()


@app.delete("/api/v1/oauth/grants/{consent_id}")
def oauth_grant_revoke(consent_id: str, request: Request):
    p = require(request, "oauth:admin")
    row = oauth.revoke_consent(consent_id)
    log(p.actor, "oauth.consent_revoked", "oauth_consent", consent_id, request)
    return row


@app.get("/api/v1/dr/summary")
def disaster_recovery_summary(request: Request):
    require(request, "dr:admin")
    return dr.summary()


@app.get("/api/v1/dr/artifacts")
def disaster_recovery_artifacts(request: Request, limit: int = 100):
    require(request, "dr:admin")
    return dr.artifacts(limit)


@app.get("/api/v1/dr/restore-tests")
def disaster_recovery_restore_tests(request: Request, limit: int = 50):
    require(request, "dr:admin")
    return dr.restore_tests(limit)


@app.get("/api/v1/dr/replication-runs")
def disaster_recovery_replication_runs(request: Request, limit: int = 50):
    require(request, "dr:admin")
    return dr.replication_runs(limit)


@app.get("/api/v1/dr/requests")
def disaster_recovery_requests(request: Request, limit: int = 30):
    require(request, "dr:admin")
    return dr.recent_requests(limit)


@app.post("/api/v1/dr/scan", status_code=202)
def disaster_recovery_scan(request: Request):
    p = require(request, "dr:admin")
    row = dr.queue_request("scan", p.actor)
    log(p.actor, "dr.scan_queued", "dr_request", str(row["id"]), request)
    return row


@app.post("/api/v1/dr/restore-test", status_code=202)
def disaster_recovery_restore_test(request: Request):
    p = require(request, "dr:admin")
    row = dr.queue_request("restore_test", p.actor)
    log(p.actor, "dr.restore_test_queued", "dr_request", str(row["id"]), request)
    return row


@app.post("/api/v1/dr/replicate", status_code=202)
def disaster_recovery_replicate(request: Request):
    p = require(request, "dr:admin")
    row = dr.queue_request("replicate", p.actor)
    log(p.actor, "dr.replication_queued", "dr_request", str(row["id"]), request)
    return row


@app.get("/api/v1/audit")
def audit_list(request: Request, limit: int = 100):
    require(request, "audit:read")
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, actor, action, entity_type, entity_id, ip_address, reason, created_at
            FROM audit_log
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (min(max(limit, 1), 500),),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/v1/keys")
def keys_list(request: Request):
    require(request, "keys:admin")
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, name, key_prefix, scopes, created_at, last_used_at, revoked_at
            FROM api_keys
            WHERE project_id=%s
            ORDER BY created_at DESC
            """,
            (current_project_id(),),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/v1/keys", status_code=201)
def key_create(body: ApiKeyCreate, request: Request):
    p = require(request, "keys:admin")
    allowed = set(ADMIN_SCOPES) & p.scopes
    unknown = set(body.scopes) - allowed
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unavailable scopes: {sorted(unknown)}")
    token, prefix, digest = generate_api_key()
    with connect() as conn:
        row = conn.execute(
            """
            INSERT INTO api_keys(owner_id, name, key_prefix, key_hash, scopes, project_id)
            VALUES (%s,%s,%s,%s,%s,%s)
            RETURNING id, name, key_prefix, scopes, created_at
            """,
            (p.user_id, body.name, prefix, digest, body.scopes, current_project_id()),
        ).fetchone()
        conn.commit()
    result = dict(row)
    result["token"] = token
    result["warning"] = "Shown once. Store this token securely."
    log(p.actor, "api_key.created", "api_key", str(row["id"]), request, new_data={k: v for k, v in result.items() if k != "token"})
    return result


@app.post("/api/v1/keys/{key_id}/rotate")
def key_rotate(key_id: UUID, request: Request):
    principal = require(request, "keys:admin")
    token, prefix, digest = generate_api_key()
    with connect() as conn:
        current = conn.execute(
            """
            UPDATE api_keys SET revoked_at=now()
            WHERE id=%s AND project_id=%s AND revoked_at IS NULL
            RETURNING owner_id, name, scopes
            """,
            (key_id, current_project_id()),
        ).fetchone()
        if not current:
            raise HTTPException(status_code=404, detail="Active key not found")
        if not set(current["scopes"]).issubset(principal.scopes):
            raise HTTPException(status_code=403, detail="Cannot rotate a key with additional permissions")
        replacement = conn.execute(
            """
            INSERT INTO api_keys(owner_id, name, key_prefix, key_hash, scopes, project_id)
            VALUES (%s,%s,%s,%s,%s,%s)
            RETURNING id, name, key_prefix, scopes, created_at
            """,
            (current["owner_id"], current["name"], prefix, digest, current["scopes"], current_project_id()),
        ).fetchone()
        conn.execute(
            """INSERT INTO audit_log(actor, action, entity_type, entity_id, ip_address, new_data)
               VALUES (%s, 'api_key.rotated', 'api_key', %s, %s, %s::jsonb)""",
            (principal.actor, str(key_id), client_ip(request),
             json_text({"replacement_id": str(replacement["id"]), "key_prefix": prefix})),
        )
        conn.commit()
    return {**replacement, "token": token, "warning": "Shown once. Store this token securely."}


@app.delete("/api/v1/keys/{key_id}")
def key_revoke(key_id: str, request: Request):
    p = require(request, "keys:admin")
    with connect() as conn:
        row = conn.execute(
            """
            UPDATE api_keys SET revoked_at=now()
            WHERE id=%s AND project_id=%s AND revoked_at IS NULL
            RETURNING id, name, revoked_at
            """,
            (key_id, current_project_id()),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Active key not found")
        conn.commit()
    log(p.actor, "api_key.revoked", "api_key", key_id, request)
    return dict(row)


def notification_user(request: Request):
    principal = require(request, "memory:read")
    if principal.auth_type not in {"session", "mobile"} or not principal.is_admin or not principal.user_id:
        raise HTTPException(status_code=403, detail="Administrator browser or mobile session required")
    return principal


@app.get("/api/v1/notifications")
def notification_inbox(request: Request, dismissed: bool = False):
    return notifications.inbox(notification_user(request).user_id, dismissed=dismissed)


@app.post("/api/v1/notifications/refresh")
def notification_refresh(request: Request):
    principal = notification_user(request)
    check_rate(request, "notification_refresh", 6, 60)
    notifications.refresh()
    return notifications.inbox(principal.user_id)


@app.post("/api/v1/notifications/{notification_id}/read")
def notification_read(notification_id: UUID, request: Request):
    return notifications.mark(str(notification_id), notification_user(request).user_id)


@app.post("/api/v1/notifications/{notification_id}/dismiss")
def notification_dismiss(notification_id: UUID, request: Request):
    return notifications.mark(str(notification_id), notification_user(request).user_id, dismiss=True)



@app.get("/api/v1/notifications/telegram")
def telegram_config(request: Request):
    notification_user(request)
    return telegram.configuration()


@app.put("/api/v1/notifications/telegram")
def telegram_configure(body: telegram.TelegramSettings, request: Request):
    principal = notification_user(request)
    result = telegram.configure(body)
    log(principal.actor, "notifications.telegram_configured", "project", current_project_id(), request,
        new_data={"enabled": body.enabled})
    return result


@app.post("/api/v1/notifications/telegram/test")
def telegram_test(request: Request):
    notification_user(request)
    check_rate(request, "telegram_test", 3, 60)
    return telegram.test_delivery()

app.mount("/", mcp_app)
