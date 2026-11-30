"""Ensure all runtime-visible Engram versions agree with the root VERSION."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_release_metadata_matches_version():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version and version.count(".") == 2
    web = json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))
    web_lock = json.loads((ROOT / "web/package-lock.json").read_text(encoding="utf-8"))
    mobile = json.loads((ROOT / "mobile/package.json").read_text(encoding="utf-8"))
    expo = json.loads((ROOT / "mobile/app.json").read_text(encoding="utf-8"))["expo"]
    assert web["version"] == version
    assert web_lock["version"] == version
    assert web_lock["packages"][""]["version"] == version
    assert mobile["version"] == version
    assert expo["version"] == version
    assert expo["extra"]["release"] == version
    api = (ROOT / "backend/app/main.py").read_text(encoding="utf-8")
    mcp = (ROOT / "backend/app/mcp_server.py").read_text(encoding="utf-8")
    dr_monitor = (ROOT / "ops/dr-monitor/monitor.sh").read_text(encoding="utf-8")
    assert f'version="{version}"' in api
    assert f'"version": "{version}"' in api
    assert f'version="{version}"' in mcp
    assert f"starting version={version}" in dr_monitor
