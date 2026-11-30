#!/usr/bin/env python3
"""Read-only, local Engram release snapshot. Never prints Docker environment variables."""
import argparse
from datetime import datetime, timezone
from html import escape
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import subprocess

SERVICES = {
    "api": "memorybank-api-1",
    "web": "memorybank-web-1",
    "worker": "memorybank-worker-1",
    "connector-scheduler": "memorybank-connector-scheduler-1",
}
SHA_PATTERN = re.compile(r":forge-([a-f0-9]{40})$")


def image_release(image):
    match = SHA_PATTERN.search(image or "")
    return match.group(1) if match else None


def release_from_services(services):
    """Do not report an all-green release if any service is missing or mismatched."""
    if set(services) != set(SERVICES):
        return None
    shas = {image_release(row.get("image")) for row in services.values()}
    if len(shas) != 1 or None in shas:
        return None
    if not all(row.get("running") for row in services.values()):
        return None
    return shas.pop()


def inspect():
    rows = {}
    error = None
    try:
        result = subprocess.run(
            ["docker", "inspect", *SERVICES.values()],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if result.returncode:
            error = "One or more containers could not be inspected"
        raw = json.loads(result.stdout or "[]")
        for item in raw:
            name = item.get("Name", "").lstrip("/")
            service = next((label for label, expected in SERVICES.items() if expected == name), None)
            if not service:
                continue
            state = item.get("State") or {}
            health = state.get("Health") or {}
            rows[service] = {
                "running": state.get("Running") is True,
                "health": health.get("Status", "not-configured"),
                "image": (item.get("Config") or {}).get("Image", ""),
                "restarts": item.get("RestartCount", 0),
            }
    except (OSError, ValueError, subprocess.TimeoutExpired):
        error = "Docker inspection unavailable"
    for service in SERVICES:
        rows.setdefault(service, {
            "running": False, "health": "unknown", "image": "", "restarts": None,
        })
    return rows, error


def probe(path):
    conn = HTTPConnection("127.0.0.1", 8080, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        code = response.status
        body = response.read(4096)
        if path == "/health" and code == 200:
            try:
                return {"http": code, "healthy": json.loads(body).get("status") == "ok"}
            except (ValueError, UnicodeDecodeError, AttributeError):
                return {"http": code, "healthy": False}
        return {"http": code, "healthy": code == 200}
    except (OSError, TimeoutError):
        return {"http": None, "healthy": False}
    finally:
        conn.close()


def rollback_release(file):
    try:
        content = file.read_text(encoding="utf-8")
        shas = set(re.findall(r":forge-([a-f0-9]{40})", content))
        return next(iter(shas)) if len(shas) == 1 else None
    except (OSError, UnicodeError):
        return None


def latest_encrypted_backup(directory):
    try:
        files = (p for p in directory.glob("*.enc") if p.is_file() and not p.is_symlink())
        latest = max(files, key=lambda p: p.stat().st_mtime)
        stat = latest.stat()
        return {
            "created_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "size_bytes": stat.st_size,
        }
    except (OSError, ValueError):
        return None


def collect(compose_root, rollback_path):
    services, error = inspect()
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "current_release": release_from_services(services),
        "consistent_running_release": release_from_services(services) is not None,
        "services": services,
        "docker_error": error,
        "http": {"api": probe("/health"), "web": probe("/")},
        "rollback_target": rollback_release(rollback_path),
        "backups": {
            "postgres": latest_encrypted_backup(compose_root / "backups/postgres"),
            "objects": latest_encrypted_backup(compose_root / "backups/objects"),
        },
        "caveat": "Snapshot only: not a deployment history, backup restore test, or health-monitoring service.",
    }


def render_html(data):
    def show(value):
        return escape(str(value if value is not None else "UNKNOWN"))

    entries = "".join(
        "<tr><td>" + show(service) + "</td><td>" + show(row["running"]) +
        "</td><td>" + show(row["health"]) + "</td><td>" +
        show(image_release(row["image"])) + "</td><td>" + show(row["restarts"]) + "</td></tr>"
        for service, row in data["services"].items()
    )
    backups = "".join(
        "<li>" + show(k) + ": " + show(v["created_at"] if v else "not found") + "</li>"
        for k, v in data["backups"].items()
    )
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Engram deployment snapshot</title>
<style>body{font:16px system-ui;background:#101827;color:#e9f1ff;max-width:980px;margin:3rem auto;padding:0 1rem}
section{background:#1b2840;border-radius:12px;padding:1rem 1.4rem;margin:1rem 0;overflow-x:auto}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:.7rem;border-bottom:1px solid #364259}
code{overflow-wrap:anywhere}small{color:#a8bbd4}</style>
<h1>Engram deployment snapshot</h1>
<small>Local, read-only report. Do not publish publicly.</small>
<section><p>Current release: <code>""" + show(data["current_release"]) + """</code></p>
<p>Rollback target: <code>""" + show(data["rollback_target"]) + """</code></p>
<p>API: """ + show(data["http"]["api"]) + """</p><p>Web: """ + show(data["http"]["web"]) + """</p></section>
<section><h2>Application containers</h2><table><thead><tr><th>Service</th><th>Running</th><th>Health</th>
<th>Release</th><th>Restarts</th></tr></thead><tbody>""" + entries + """</tbody></table></section>
<section><h2>Latest local encrypted backups</h2><ul>""" + backups + """</ul></section>
<small>Generated """ + show(data["generated_at"]) + """. Verify health checks and restore tests separately.
Unknown values are not healthy results.</small></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-root", type=Path, default=Path("/opt/memorybank/memorybank"))
    parser.add_argument("--rollback-file", type=Path, default=Path("/var/lib/forge-engram/previous.yml"))
    parser.add_argument("--html", action="store_true", help="Write standalone HTML to stdout; otherwise JSON")
    args = parser.parse_args()
    snapshot = collect(args.compose_root, args.rollback_file)
    print(render_html(snapshot) if args.html else json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
