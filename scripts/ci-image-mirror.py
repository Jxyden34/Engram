"""CI-only registry fallback for digest-pinned public Docker Hub dependencies."""
from pathlib import Path
import os
import re

SOURCE = re.compile(
    r"^(\s*(?:image:|FROM)\s+)(?:docker\.io/)?"
    r"(pgvector/pgvector|redis|caddy|ollama/ollama|pgsty/silo|pgsty/mc)"
    r"(?::[\w.-]+)?(@sha256:[a-f0-9]{64})(?=\s|$)", re.MULTILINE,
)


def mirror(text: str) -> str:
    def replacement(match):
        prefix, repo, digest = match.groups()
        path = repo if "/" in repo else "library/" + repo
        return prefix + "mirror.gcr.io/" + path + digest

    return SOURCE.sub(replacement, text)


if __name__ == "__main__":
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_JOB") != "docker":
        raise SystemExit("Only for the disposable Docker CI checkout")
    for name, count in (("docker-compose.yml", 5), ("ops/minio-init/Dockerfile", 1),
                        ("ops/object-backup/Dockerfile", 1)):
        path = Path(name)
        original = path.read_text()
        if len(SOURCE.findall(original)) != count:
            raise SystemExit(f"Review pinned dependencies in {name}")
        path.write_text(mirror(original))
