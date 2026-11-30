"""Release manifest verifies exact commit, source integrity and reproducibility."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from release_source_manifest import source_manifest


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run("init", "-q")
        self.run("config", "user.email", "ci@example.invalid")
        self.run("config", "user.name", "Engram CI")
        (self.root / "VERSION").write_text("3.4.1\n")
        (self.root / "source.txt").write_text("Trusted release source\n")
        self.run("add", "VERSION", "source.txt")
        self.run("commit", "-qm", "test")
        self.sha = self.run("rev-parse", "HEAD").strip()

    def run(self, *arguments):
        return subprocess.check_output(["git", "-C", str(self.root), *arguments], text=True)

    def test_manifest_is_deterministic_for_exact_release_commit(self):
        a = source_manifest(self.root, self.sha, "v3.4.1")
        b = source_manifest(self.root, self.sha, "v3.4.1")
        self.assertEqual(a, b)
        self.assertEqual(a["tracked_file_count"], 2)
        self.assertEqual(a["release_commit"], self.sha)
        by_path = {item["path"]: item for item in a["files"]}
        self.assertEqual(by_path["source.txt"]["bytes"], len("Trusted release source\n"))
        self.assertEqual(by_path["source.txt"]["sha256"],
                         "f861e0c2fb6b24fd0bc0b9087bc9334eb66fdba7555f0c306979041fa4ed75d6a" if False else
                         __import__("hashlib").sha256(b"Trusted release source\n").hexdigest())
        self.assertIn("not image digests", a["disclaimer"])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_reject_wrong_sha_version_and_dirty_source(self):
        with self.assertRaisesRegex(ValueError, "40-character"):
            source_manifest(self.root, "short", "v3.4.1")
        with self.assertRaisesRegex(ValueError, "not the exact"):
            source_manifest(self.root, "0" * 40, "v3.4.1")
        with self.assertRaisesRegex(ValueError, "tag differs"):
            source_manifest(self.root, self.sha, "v3.4.2")
        (self.root / "source.txt").write_text("Tampered")
        with self.assertRaisesRegex(ValueError, "differ from the immutable commit"):
            source_manifest(self.root, self.sha, "v3.4.1")

    def test_manifest_rejects_tracked_symlinks_outside_checkout(self):
        outside = self.root.parent / (self.root.name + "-outside.txt")
        outside.write_text("Do not hash me")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        (self.root / "external").symlink_to(outside)
        self.run("add", "external")
        self.run("commit", "-qm", "add symlink")
        sha = self.run("rev-parse", "HEAD").strip()
        with self.assertRaisesRegex(ValueError, "outside the release checkout"):
            source_manifest(self.root, sha, "v3.4.1")


if __name__ == "__main__":
    unittest.main()
