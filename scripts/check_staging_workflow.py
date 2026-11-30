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
            ["sh", "-n"], input=run, text=True, capture_output=True, check=False
        )
        if proc.returncode:
            raise AssertionError(f"{job_name}: {step['name']}: {proc.stderr}")
print("Forgejo workflow YAML and shell syntax verified.")
