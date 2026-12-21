"""Regression checks for the v3.2.2 read-only health uptime field."""

from pathlib import Path

from app.main import health


def test_health_includes_release_and_process_uptime():
    first = health()
    second = health()
    assert first["status"] == "ok"
    assert first["service"] == "engram"
    version = (Path(__file__).resolve().parents[2] / "VERSION").read_text(encoding="utf-8").strip()
    assert first["version"] == version
    assert isinstance(first["uptime_seconds"], int)
    assert first["uptime_seconds"] >= 0
    assert second["uptime_seconds"] >= first["uptime_seconds"]
