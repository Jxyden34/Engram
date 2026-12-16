"""Bounded selected-source snapshots. Only complete enumerations can retire old sources."""
import hashlib
import json
import os
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx

from app import source_auth
from app.database import connect, current_project_id

GRAPH = "https://graph.microsoft.com/v1.0"
GOOGLE = "https://www.googleapis.com/drive/v3/files"
DROPBOX = "https://api.dropboxapi.com/2/files/"
NOTION = "https://api.notion.com/v1"
MAX_ITEMS = 250
MAX_FILE = 4 * 1024 * 1024
MAX_BYTES = 24 * 1024 * 1024
ROOT = "/run/engram-notes"


@dataclass
class Source:
    key: str
    title: str
    revision: str
    url: str | None
    fetch: object
    suffix: str = ".md"


def _text(value):
    from app.connectors import _PlainTextHTML
    parser = _PlainTextHTML()
    parser.feed(value)
    return "".join(parser.parts).strip()


def _link(url):
    if url and url.startswith("https://") and not urlsplit(url).username:
        return url
    return None


def _bounded(response):
    data = bytearray()
    for chunk in response.iter_bytes(65536):
        if len(data) + len(chunk) > MAX_FILE:
            raise ValueError("File too large")
        data.extend(chunk)
    return bytes(data)


def request(method, url, token, *, raw=False, headers=None, **kwargs):
    # Provider pagination and preauthenticated download links must never receive another provider's token.
    host = urlsplit(url)
    if host.scheme != "https" or host.netloc not in {
        "graph.microsoft.com", "www.googleapis.com", "api.dropboxapi.com",
        "content.dropboxapi.com", "api.notion.com",
    }:
        raise ValueError("Unexpected service origin")
    with httpx.stream(method, url, headers={"Authorization": "Bearer " + token, **(headers or {})},
                      timeout=25, follow_redirects=False, **kwargs) as response:
        if raw and host.netloc == "graph.microsoft.com" and response.status_code == 302:
            location = response.headers["location"]
            dest = urlsplit(location)
            if (dest.scheme != "https" or dest.port not in (443, None) or dest.username or
                    not (dest.hostname or "").endswith((".sharepoint.com", ".files.1drv.com", ".storage.live.com"))):
                raise ValueError("Unexpected download origin")
            with httpx.stream("GET", location, timeout=25, follow_redirects=False) as download:
                download.raise_for_status()
                return _bounded(download)
        if response.status_code == 401 and host.netloc == "api.notion.com":
            raise source_auth.GrantRevoked("Authorization expired or revoked")
        response.raise_for_status()
        data = _bounded(response)
        return data if raw else json.loads(data)


def _graph_list(path, token, params):
    url = GRAPH + path
    for _ in range(12):
        page = request("GET", url, token, params=params, headers={"Prefer": 'outlook.body-content-type="text", IdType="ImmutableId"'})
        yield from page["value"]
        url = page.get("@odata.nextLink")
        if not url:
            return
        if urlsplit(url).netloc != "graph.microsoft.com" or not url.startswith(GRAPH + "/"):
            raise ValueError("Invalid continuation")
        params = None
    raise ValueError("Too many pages")


def graph_items(kind, config, token):
    target = quote(config["target"], safe="")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    since = (now - timedelta(days=30)).isoformat()
    params = {"$top": "50"}
    if kind == "outlook":
        path = f"/me/mailFolders/{target}/messages"
        params.update({"$filter": "receivedDateTime ge " + since,
                       "$select": "id,subject,from,receivedDateTime,body,webLink,changeKey"})
    elif kind == "m365_calendar":
        path = f"/me/calendars/{target}/calendarView"
        params.update({"startDateTime": since, "endDateTime": (now + timedelta(days=90)).isoformat(),
                       "$select": "id,subject,body,start,end,location,isCancelled,seriesMasterId,webLink,changeKey"})
    elif kind == "onenote":
        path = f"/me/onenote/sections/{target}/pages"
    else:
        drive = "/me/drive" if kind == "onedrive" else "/drives/" + quote(config["drive"], safe="")
        path = f"{drive}/items/{target}/children"
        params["$select"] = "id,name,file,size,eTag,webUrl,deleted,remoteItem"
    for row in _graph_list(path, token, params):
        key = row["id"]
        if row.get("deleted") or row.get("@removed") or row.get("isCancelled"):
            continue
        if kind in {"outlook", "m365_calendar"}:
            title = row.get("subject") or "(untitled)"
            body = row.get("body") or {}
            text = body.get("content", "")
            if body.get("contentType", "").lower() == "html":
                text = _text(text)
            if kind == "outlook":
                sender = (row.get("from") or {}).get("emailAddress", {}).get("address", "")
                context = f"From: {sender}\nReceived: {row['receivedDateTime']}"
            else:
                context = "\n".join(f"{k}: {row.get(k)}" for k in ("start","end","location","seriesMasterId"))
            raw = f"# {title}\n{context}\n\n{text}".encode()
            yield Source(key, title, row.get("changeKey", ""), _link(row.get("webLink")), lambda data=raw: data)
        elif kind == "onenote":
            url = GRAPH + "/me/onenote/pages/" + quote(key, safe="") + "/content"
            def note(endpoint=url):
                return _text(request("GET", endpoint, token, raw=True).decode()).encode()
            yield Source(key, row.get("title") or "OneNote", row["lastModifiedDateTime"],
                         _link(row.get("links", {}).get("oneNoteWebUrl", {}).get("href")), note)
        elif "file" in row and not row.get("remoteItem"):
            url = GRAPH + drive + "/items/" + quote(key, safe="") + "/content"
            yield Source(key, row["name"], row["eTag"], _link(row.get("webUrl")),
                         lambda endpoint=url: request("GET", endpoint, token, raw=True),
                         PurePosixPath(row["name"]).suffix.lower())


def drive_items(config, token):
    params = {"q": "'" + config["target"] + "' in parents and trashed=false",
              "pageSize": 100, "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,version,webViewLink)",
              "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
    for _ in range(10):
        page = request("GET", GOOGLE, token, params=params)
        if page.get("incompleteSearch"):
            raise ValueError("Incomplete Drive listing")
        for row in page["files"]:
            url = GOOGLE + "/" + quote(row["id"], safe="")
            suffix = PurePosixPath(row["name"]).suffix.lower()
            if row["mimeType"] == "application/vnd.google-apps.document":
                url += "/export?mimeType=text%2Fplain"
                suffix = ".txt"
            elif row["mimeType"].startswith("application/vnd.google-apps."):
                continue
            else:
                url += "?alt=media&supportsAllDrives=true"
            yield Source(row["id"], row["name"], str(row["version"]), _link(row.get("webViewLink")),
                         lambda endpoint=url: request("GET", endpoint, token, raw=True), suffix)
        if not page.get("nextPageToken"):
            return
        params["pageToken"] = page["nextPageToken"]
    raise ValueError("Drive page limit")


def dropbox_items(config, token):
    url = DROPBOX + "list_folder"
    params = {"path": "/" + config["target"], "recursive": False, "limit": 100}
    for _ in range(10):
        page = request("POST", url, token, json=params)
        for row in page["entries"]:
            if row[".tag"] != "file":
                continue
            def download(key=row["id"]):
                return request("POST", "https://content.dropboxapi.com/2/files/download", token, raw=True,
                               headers={"Dropbox-API-Arg": json.dumps({"path": key})})
            yield Source(row["id"], row["name"], row["rev"], None, download, PurePosixPath(row["name"]).suffix.lower())
        if not page["has_more"]:
            return
        url, params = DROPBOX + "list_folder/continue", {"cursor": page["cursor"]}
    raise ValueError("Dropbox page limit")


def notion_items(config, token):
    page_id = quote(config["target"], safe="")
    headers = {"Notion-Version": "2025-09-03"}
    page = request("GET", NOTION + "/pages/" + page_id, token, headers=headers)
    if page.get("archived") or page.get("in_trash"):
        return
    title = next(("".join(t["plain_text"] for t in x["title"]) for x in page["properties"].values()
                  if x.get("type") == "title"), "") or "Notion"
    def download():
        lines = ["# " + title]
        params = {"page_size": 100}
        for _ in range(10):
            part = request("GET", NOTION + "/blocks/" + page_id + "/children", token, params=params, headers=headers)
            for block in part["results"]:
                values = block.get(block["type"], {}).get("rich_text", [])
                lines.append("".join(t["plain_text"] for t in values))
            if not part["has_more"]:
                return "\n".join(lines).encode()
            params["start_cursor"] = part["next_cursor"]
        raise ValueError("Notion page limit")
    yield Source(page["id"], title, page["last_edited_time"], _link(page.get("url")), download)


def markdown_items(config):
    # Every component is opened relative to a pinned directory. The worker mount is read-only.
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(ROOT, flags)
    try:
        for part in [current_project_id(), *config["target"].split("/")]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.scandir(fd) as entries:
            for index, entry in enumerate(entries):
                if index >= 1000:
                    raise ValueError("Folder limit")
                if entry.name.startswith(".") or not entry.name.lower().endswith(".md"):
                    continue
                if not entry.is_file(follow_symlinks=False):
                    raise ValueError("Expected regular Markdown file")
                handle = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(handle, "rb") as file:
                    info = os.fstat(handle)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
                        raise ValueError("Unsupported local file")
                    data = file.read(MAX_FILE + 1)
                    if len(data) > MAX_FILE:
                        raise ValueError("File limit")
                    data.decode("utf-8")
                yield Source(entry.name, entry.name, hashlib.sha256(data).hexdigest(), None,
                             lambda raw=data: raw)
    finally:
        os.close(fd)


def sources(kind, config, connector):
    if kind == "markdown":
        return markdown_items(config)
    token = source_auth.access(connector)
    if kind == "google_drive":
        return drive_items(config, token)
    if kind == "dropbox":
        return dropbox_items(config, token)
    if kind == "notion":
        return notion_items(config, token)
    return graph_items(kind, config, token)


def _retire(conn, document_id):
    if document_id:
        conn.execute("UPDATE documents SET deleted_at=now() WHERE id=%s AND deleted_at IS NULL", (document_id,))
        conn.execute("""UPDATE document_candidate_memories SET status='rejected',
                        reviewed_by='system:source-retired',reviewed_at=now(),updated_at=now()
                        WHERE document_id=%s AND status='pending'""", (document_id,))


def sync(connector, run_id, counters):
    from app.connectors import _upsert_source_item
    kind, cid = connector["connector_type"], connector["id"]
    config = source_auth.selection(kind, connector["config"])
    with connect() as conn:
        previous = {row["external_id"]:row for row in conn.execute("""
            SELECT external_id,document_id,title,metadata,external_url FROM connector_items WHERE connector_id=%s
        """, (cid,)).fetchall()}
    seen = set()
    size = 0
    for index, source in enumerate(sources(kind, config, connector)):
        if index >= MAX_ITEMS or source.key in seen:
            raise ValueError("Incomplete or ambiguous folder")
        if source.suffix not in {".txt",".md",".pdf",".docx",".csv"}:
            counters["skipped"] += 1
            continue
        seen.add(source.key)
        counters["seen"] += 1
        old = previous.get(source.key)
        if (old and old["document_id"] and source.revision and old["metadata"].get("revision") == source.revision
                and old["title"] == source.title and old["external_url"] == source.url):
            counters["skipped"] += 1
            continue
        raw = source.fetch()
        size += len(raw)
        if not raw or len(raw) > MAX_FILE or size > MAX_BYTES:
            raise ValueError("Sync size limit")
        if source.suffix in {".txt", ".md", ".csv"}:
            raw.decode("utf-8")
        metadata = {"target": config["target"], "revision": source.revision, "title": source.title}
        filename = kind + "-" + hashlib.sha256(source.key.encode()).hexdigest()[:20] + source.suffix
        with connect() as conn:
            if not conn.execute("SELECT id FROM connectors WHERE id=%s AND enabled FOR SHARE", (cid,)).fetchone():
                raise ValueError("Connector paused")
            changed = _upsert_source_item(connector, run_id, source.key, kind, source.title, source.url,
                                          raw, filename, None, None, metadata, source_type=kind)
            if old and changed:
                _retire(conn, old["document_id"])
            elif old and old["document_id"]:
                conn.execute("""UPDATE documents SET source_ref=%s,source_metadata=source_metadata || %s::jsonb
                                WHERE id=%s""", (source.url, json.dumps(metadata), old["document_id"]))
        counters["changed" if changed else "skipped"] += 1
    # Never infer deletion from a partial listing or an interrupted/failed request.
    with connect() as conn:
        if not conn.execute("SELECT id FROM connectors WHERE id=%s AND enabled FOR SHARE", (cid,)).fetchone():
            return
        for key in previous.keys() - seen:
            _retire(conn, previous[key]["document_id"])
            conn.execute("DELETE FROM connector_items WHERE connector_id=%s AND external_id=%s", (cid, key))
            counters["changed"] += 1
