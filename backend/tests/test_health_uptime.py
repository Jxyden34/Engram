"""Regression checks for the v3.2.2 read-only health uptime field."""

from app.main import health


def test_health_includes_release_and_process_uptime():
    first = health()
    second = health()
    assert first["status"] == "ok"
    assert first["service"] == "engram"
    assert first["version"] == "3.2.3"
    assert isinstance(first["uptime_seconds"], int)
    assert first["uptime_seconds"] >= 0
    assert second["uptime_seconds"] >= first["uptime_seconds"]
