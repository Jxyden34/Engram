"""Read-only connector consent. Credentials and PKCE state never enter project JSON."""
import base64
import hashlib
import json
import re
import secrets
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from fastapi import HTTPException
from redis import Redis

from app.config import settings
from app.database import connect, current_project_id

MS = "https://login.microsoftonline.com/common/oauth2/v2.0/"
PROVIDERS = {
    "outlook": ("microsoft", "Mail.Read"),
    "m365_calendar": ("microsoft", "Calendars.Read"),
    "onedrive": ("microsoft", "Files.Read"),
    "sharepoint": ("microsoft", "Files.Read.All"),
    "onenote": ("microsoft", "Notes.Read"),
    "google_drive": ("drive", "https://www.googleapis.com/auth/drive.readonly"),
    "dropbox": ("dropbox", "files.metadata.read files.content.read"),
    "notion": ("notion", ""),
}
URLS = {
    "microsoft": (MS + "authorize", MS + "token"),
    "drive": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"),
    "dropbox": ("https://www.dropbox.com/oauth2/authorize", "https://api.dropboxapi.com/oauth2/token"),
    "notion": ("https://api.notion.com/v1/oauth/authorize", "https://api.notion.com/v1/oauth/token"),
}


def selection(kind, data):
    if kind not in PROVIDERS and kind != "markdown":
        raise HTTPException(422, "Unknown source")
    target = str(data.get("target") or "").strip()
    if kind in {"markdown", "dropbox"}:
        parts = target.split("/")
        if len(parts) > 8 or any(not re.fullmatch(r"[\w][\w .-]{0,99}", p) or p.endswith((".", " ")) for p in parts):
            raise HTTPException(422, "Select a relative subfolder without hidden or special path components")
    elif not re.fullmatch(r"[A-Za-z0-9_!=.+~-]{1,512}", target) or target in {".", ".."}:
        raise HTTPException(422, "Select one folder, calendar, section or page by ID")
    config = {"target": target}
    if kind == "sharepoint":
        drive = str(data.get("drive") or "")
        if not re.fullmatch(r"[A-Za-z0-9_!=-]{1,256}", drive):
            raise HTTPException(422, "A SharePoint drive ID is required")
        config["drive"] = drive
    return config


def _client(kind):
    provider = PROVIDERS[kind][0]
    cfg = settings()
    return getattr(cfg, provider + "_client_id"), getattr(cfg, provider + "_client_secret")


def redirect(kind):
    return settings().public_origin.rstrip("/") + "/api/v1/connectors/sources/" + kind + "/callback"


def capabilities():
    from app.connectors import _google_encryption_key
    return {kind: {"available": bool(all(_client(kind)) and _google_encryption_key()),
                   "redirect_uri": redirect(kind), "scope": scope} for kind, (_, scope) in PROVIDERS.items()}


def _state_key(kind, state):
    return "source:" + kind + ":" + hashlib.sha256(state.encode()).hexdigest()


def start(kind, data, principal, session_hash):
    if kind not in PROVIDERS:
        raise HTTPException(422, "Unknown provider")
    config = selection(kind, data)
    if not capabilities()[kind]["available"]:
        raise HTTPException(503, "Configure provider and encryption before connecting")
    provider, scope = PROVIDERS[kind]
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(32)
    record = {"session": session_hash, "user": principal.user_id, "project": current_project_id(),
              "config": config, "verifier": verifier, "name": str(data.get("name") or kind).strip()[:200] or kind}
    if not Redis.from_url(settings().redis_url).set(_state_key(kind, state), json.dumps(record), nx=True, ex=600):
        raise HTTPException(503, "Cannot start authorization")
    params = {"client_id": _client(kind)[0], "response_type": "code", "redirect_uri": redirect(kind), "state": state}
    if provider == "notion":
        params["owner"] = "user"
    else:
        params.update(scope=scope, code_challenge_method="S256",
                      code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("="))
    if provider == "microsoft":
        params.update(prompt="select_account", scope=scope + " offline_access")
    elif provider == "drive":
        params.update(access_type="offline", prompt="consent select_account")
    elif provider == "dropbox":
        params.update(token_access_type="offline", force_reapprove="true")
    return URLS[provider][0] + "?" + urlencode(params)


class GrantRevoked(RuntimeError):
    """The provider rejected the stored grant, as opposed to an individual request."""


def check_refresh(response):
    if response.status_code in (400, 401):
        try:
            body = response.json()
        except ValueError:
            return
        if isinstance(body, dict) and body.get("error") == "invalid_grant":
            raise GrantRevoked("Authorization expired or revoked")


def _exchange(kind, params):
    provider, scope = PROVIDERS[kind]
    client, secret = _client(kind)
    url = URLS[provider][1]
    if not client or not secret:
        raise RuntimeError("Connector configuration missing")
    try:
        if provider == "notion":
            response = httpx.post(url, auth=(client, secret), json=params, timeout=20)
        else:
            response = httpx.post(url, data={**params, "client_id": client, "client_secret": secret}, timeout=20)
        if params["grant_type"] == "refresh_token":
            check_refresh(response)
        response.raise_for_status()
        tokens = response.json()
        if not isinstance(tokens.get("access_token"), str) or not tokens["access_token"]:
            raise ValueError()
        if tokens.get("scope") and scope:
            granted = {item.removeprefix("https://graph.microsoft.com/") for item in tokens["scope"].split()}
            if not set(scope.split()) <= granted or granted - set(scope.split()) - {"offline_access","openid","email","profile"}:
                raise ValueError()
        return tokens
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise RuntimeError("Provider declined the read-only grant. Check scopes or reconnect.") from None


def finish(kind, state, code, principal, session_hash):
    from app.connectors import _encrypt_google_token
    if kind not in PROVIDERS or not state:
        raise HTTPException(400, "Unknown authorization")
    raw = Redis.from_url(settings().redis_url).getdel(_state_key(kind, state))
    record = json.loads(raw) if raw else {}
    if (not secrets.compare_digest(record.get("session", ""), session_hash)
            or record.get("user") != principal.user_id or record.get("project") != current_project_id()):
        raise HTTPException(400, "Authorization expired or project or session changed")
    if not code:
        return None
    params = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect(kind)}
    if kind != "notion":
        params["code_verifier"] = record["verifier"]
    try:
        tokens = _exchange(kind, params)
    except RuntimeError:
        raise HTTPException(502, "Unable to verify read-only consent. Check provider settings.") from None
    refresh = tokens.get("refresh_token")
    if not refresh and kind != "notion":
        raise HTTPException(400, "Provider did not grant offline access")
    secret = {"refresh": refresh} if refresh else {"access": tokens["access_token"]}
    cid = str(uuid4())
    ciphertext = _encrypt_google_token(json.dumps(secret), cid)
    with connect() as conn:
        conn.execute("""
            INSERT INTO connectors(id,owner_id,connector_type,name,config,credential_ciphertext,created_by)
            VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s)
        """, (cid, principal.user_id, kind, record["name"], json.dumps(record["config"]), ciphertext, principal.actor))
        conn.execute("""INSERT INTO audit_log(actor,action,entity_type,entity_id,new_data)
            VALUES (%s,'connector.consent','connector',%s,%s::jsonb)""",
            (principal.actor, cid, json.dumps({"provider": kind, "scope": PROVIDERS[kind][1]})))
    return cid


def access(connector):
    from app.connectors import _decrypt_google_token, _encrypt_google_token
    cid, kind = str(connector["id"]), connector["connector_type"]
    encrypted = connector["credential_ciphertext"]
    grant = json.loads(_decrypt_google_token(encrypted, cid))
    if kind == "notion" and grant.get("access"):
        return grant["access"]
    params = {"grant_type": "refresh_token", "refresh_token": grant["refresh"]}
    if PROVIDERS[kind][0] == "microsoft":
        params["scope"] = PROVIDERS[kind][1] + " offline_access"
    tokens = _exchange(kind, params)
    if tokens.get("refresh_token") and tokens["refresh_token"] != grant["refresh"]:
        replacement = _encrypt_google_token(json.dumps({"refresh": tokens["refresh_token"]}), cid)
        with connect() as conn:
            if not conn.execute("""UPDATE connectors SET credential_ciphertext=%s
                    WHERE id=%s AND credential_ciphertext=%s RETURNING id""", (replacement, cid, encrypted)).fetchone():
                raise RuntimeError("Grant has changed")
    return tokens["access_token"]
