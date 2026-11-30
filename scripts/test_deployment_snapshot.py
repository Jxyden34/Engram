#!/usr/bin/env python3
"""Unit checks for the read-only release report; no Docker access needed."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "deployment_snapshot", Path(__file__).resolve().parents[1] / "ops/deployment-snapshot.py"
)
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.images = {
            name: {"image": f"git.hindley.tech/jxyden34/engram-api:forge-{self.sha}",
                   "running": True, "health": "not-configured", "restarts": 0}
            for name in snapshot.SERVICES
        }
        self.images["web"]["image"] = f"git.hindley.tech/jxyden34/engram-web:forge-{self.sha}"

    def test_same_running_sha(self):
        self.assertEqual(snapshot.release_from_services(self.images), self.sha)

    def test_mismatched_image_is_unknown(self):
        self.images["worker"]["image"] = "engram-api:forge-" + "b" * 40
        self.assertIsNone(snapshot.release_from_services(self.images))

    def test_stopped_service_is_unknown(self):
        self.images["api"]["running"] = False
        self.assertIsNone(snapshot.release_from_services(self.images))

    def test_missing_service_is_unknown(self):
        del self.images["worker"]
        self.assertIsNone(snapshot.release_from_services(self.images))

    def test_unversioned_image_is_unknown(self):
        self.images["web"]["image"] = "engram-web:latest"
        self.assertIsNone(snapshot.release_from_services(self.images))

    def test_html_escapes_untrusted_values(self):
        data = {"current_release": None, "rollback_target": None,
                "http": {"api": {"http": 200, "healthy": True},
                         "web": {"http": 200, "healthy": True}},
                "services": {"<unsafe>": {"running": True, "health": "ok",
                                           "image": "", "restarts": 0}},
                "backups": {"postgres": None}, "generated_at": "now"}
        page = snapshot.render_html(data)
        self.assertIn("&lt;unsafe&gt;", page)
        self.assertNotIn("<unsafe>", page)


if __name__ == "__main__":
    unittest.main()
