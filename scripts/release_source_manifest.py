#!/usr/bin/env python3
"""Deterministic manifest of *source inputs* for an immutable Engram release.

This is not an SBOM or image attestation. Its purpose is to record exactly
which tracked source files were present at the published release commit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


def git(root: Path, *arguments: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *arguments])


def source_manifest(root: Path, expected_sha: str, tag: str) -> dict:
    if not re.fullmatch(r"[a-f0-9]{40}", expected_sha):
        raise ValueError("A full 40-character lowercase commit SHA is required")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Release tag must be a stable semantic version")
    root = root.resolve(strict=True)
    current_sha = git(root, "rev-parse", "HEAD").decode("ascii").strip()
    if current_sha != expected_sha:
        raise ValueError("Checkout is not the exact published release commit")
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    if tag != f"v{version}":
        raise ValueError("Release tag differs from checkout VERSION")
    if git(root, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("Tracked release files differ from the immutable commit")

    paths = git(root, "ls-files", "-z").split(b"\x00")
    files = []
    for raw in sorted(path for path in paths if path):
        relative = raw.decode("utf-8", errors="strict")
        filename = root / relative
        resolved = filename.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError("Tracked file points outside the release checkout")
        if not filename.is_file():
            raise ValueError(f"Tracked release file missing: {relative}")
        digest = hashlib.sha256()
        length = 0
        with filename.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                length += len(chunk)
        files.append({"path": relative, "sha256": digest.hexdigest(), "bytes": length})

    return {
        "format": "engram-source-manifest-v1",
        "release_tag": tag,
        "release_commit": expected_sha,
        "tracked_file_count": len(files),
        "files": files,
        "disclaimer": "Tracked source-file integrity only; not image digests, SBOM or a signed attestation.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--sha", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", required=True, type=Path)
    options = parser.parse_args()
    result = source_manifest(options.root, options.sha, options.tag)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"Generated release source manifest: {result['tracked_file_count']} tracked files")


if __name__ == "__main__":
    main()
