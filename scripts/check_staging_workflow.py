#!/usr/bin/env python3
"""CI syntax checks for the private FORGE staging workflow without running it."""
from pathlib import Path
import subprocess
import yaml

path = Path(".forgejo/workflows/engram-docker.yml")
data = yaml.safe_load(path.read_text())
assert isinstance(data, dict), "Invalid Forgejo workflow mapping"
jobs = data["jobs"]
assert "build-images" in jobs and "deploy-staging" in jobs, "Missing staging job"
stage = jobs["deploy-staging"]
assert stage.get("needs") == "build-images", "Staging must wait for published images"
assert "ENGRAM_STAGING_ENABLED" in stage["if"], "Staging must be opt-in"
names = [step["name"] for step in stage["steps"]]
assert any("outcome" in name for name in names), "Missing staging result publication"

for job_name, job in jobs.items():
    for step in job.get("steps", []):
        if "run" not in step:
            continue
        run = step["run"]
        assert isinstance(run, str), f"Malformed run script in {job_name}"
        proc = subprocess.run(
            ["sh", "-n"], input=run.encode(), capture_output=True, check=False
        )
        if proc.returncode:
            raise AssertionError(f"{job_name}: {step['name']}: {proc.stderr}")
publish = next(s["run"] for s in jobs["build-images"]["steps"] if s["name"] == "Publish images to Forgejo Registry")
assert publish.index("registry login") < publish.index("registry set") < publish.index("image import")
assert "--blob-max 16777216 --blob-chunk 16777216" in publish
print("Forgejo workflow YAML and shell syntax verified.")

# Verify the production promotion boundary as well as the private builder.
for filename in ("auto-release", "forge-bridge", "recover-release"):
    workflow = yaml.load(Path(f".github/workflows/{filename}.yml").read_text(), Loader=yaml.BaseLoader)
    if filename == "recover-release":
        assert set(workflow["on"]) == {"workflow_dispatch"}, "Recovery must be manual"
    for job in workflow["jobs"].values():
        for step in job["steps"]:
            if "run" in step:
                subprocess.run(["bash", "-n"], input=step["run"].encode(), check=True)

bridge = Path(".github/workflows/forge-bridge.yml").read_text()
assert "git log --first-parent -1 --format=%H origin/main -- VERSION" in bridge
assert "engram-version.json" in bridge and '.status == "ok"' in bridge
print("Release workflow shell syntax and promotion guards verified.")
